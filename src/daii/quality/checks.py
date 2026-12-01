"""Checks de calidad por run de spider. Resultado en bronze/<spider>/<run_id>/quality.json.

Silver solo usa runs `ok`: ante `warn` o `fail` se publica el último run ok del spider (puede quedar viejo; el email
dice cuál se está usando). `fail` además deja el flow en Failed. Una caída legítima (la fuente de verdad perdió datos)
se destraba revisando el run y aceptándolo con `daii aceptar <spider> <run_id>`: pasa a ser la nueva base.
"""

import contextlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from daii.config import BRONZE, academicos
from daii.log import logger

DROP_WARN = 0.5  # caída relativa vs. el último run bueno que dispara warn
DROP_MIN_BASE = 5  # no comparar tipos con menos ítems que esto en el run anterior
SIN_ALARMA_PERSONA = {"link", "pagina"}  # dependen de sitios externos y oscilan


def runs(spider: str) -> list[Path]:
    """Runs de un spider, del más reciente al más antiguo."""
    d = BRONZE / spider
    return sorted((p for p in d.iterdir() if p.is_dir()), reverse=True) if d.exists() else []


def status(run: Path) -> str | None:
    q = run / "quality.json"
    return json.loads(q.read_text())["status"] if q.exists() else None


def last_good(spider: str, before: Path | None = None) -> Path | None:
    """Último run `ok` con ítems (opcionalmente, anterior a `before`)."""
    return next(
        (
            r
            for r in runs(spider)
            if (before is None or r.name < before.name) and status(r) == "ok" and (r / "items.jsonl").is_file()
        ),
        None,
    )


def counts_persona(run: Path) -> Counter:
    """Ítems por (persona, tipo)."""
    f = run / "items.jsonl"
    c: Counter = Counter()
    for line in f.open() if f.exists() else []:
        with contextlib.suppress(json.JSONDecodeError):  # última línea a medio escribir (proceso matado)
            item = json.loads(line)
            c[item.get("persona"), item["tipo"]] += 1
    return c


def _por_tipo(by_persona: Counter) -> Counter:
    c: Counter = Counter()
    for (_, tipo), n in by_persona.items():
        c[tipo] += n
    return c


def counts(run: Path) -> Counter:
    return _por_tipo(counts_persona(run))


def check(spider: str, run: Path) -> dict:
    run.mkdir(parents=True, exist_ok=True)  # si Scrapy murió antes de crear el run, igual queda su quality.json
    fails, warns = [], []
    stats_f = run / "stats.json"
    stats = json.loads(stats_f.read_text()) if stats_f.exists() else {}
    got_persona = counts_persona(run)
    got = _por_tipo(got_persona)

    if not stats:
        fails.append("sin stats.json: el proceso de Scrapy se cayó")
    elif stats.get("finish_reason") != "finished":
        fails.append(f"Scrapy no terminó con normalidad (finish_reason={stats.get('finish_reason')})")
    if not got:
        fails.append("0 ítems")
    omitidas = set(stats.get("daii/personas_omitidas", []))
    solicitadas = stats.get("daii/personas_solicitadas", 0)
    cobertura = solicitadas / (solicitadas + len(omitidas)) if omitidas else 1
    for tipo, esperado in stats.get("expect", {}).items():
        minimo = round(esperado * cobertura)
        if got[tipo] < minimo:
            fails.append(f"{tipo}: {got[tipo]} ítems, se esperaban al menos {minimo}")

    invalid = {k.rsplit("/", 1)[-1]: v for k, v in stats.items() if k.startswith("daii/invalid_item/")}
    if invalid:
        warns.append("ítems inválidos descartados: " + ", ".join(f"{k}={v}" for k, v in sorted(invalid.items())))
    # Solo errores accionables: parsers que lanzan excepción y páginas propias que no bajaron.
    # Los links relacionados caídos (daii/related_error) y los robots.txt de terceros no alertan.
    if exc := sum(v for k, v in stats.items() if k.startswith("spider_exceptions/")):
        warns.append(f"excepciones en parsers: {exc}")
    if perr := stats.get("daii/page_error"):
        warns.append(f"páginas propias que fallaron: {perr}")
    if partial := sorted(
        k.removeprefix("daii/coverage/")
        for k, v in stats.items()
        if k.startswith("daii/coverage/") and v == "incompleta"
    ):
        warns.append("pestañas incompletas: " + ", ".join(partial))
    if prev := last_good(spider, before=run):
        before_persona = counts_persona(prev)
        if omitidas:
            before_persona = Counter({k: n for k, n in before_persona.items() if k[0] not in omitidas})
        fallen = set()
        for tipo, n in _por_tipo(before_persona).items():
            if n >= DROP_MIN_BASE and got[tipo] < n * (1 - DROP_WARN):
                fallen.add(tipo)
                warns.append(f"{tipo}: cayó de {n} a {got[tipo]} ítems respecto del run {prev.name}")
        # Una pestaña que no cargó para una sola persona se diluye en el total: se compara también por persona.
        # Se omiten los tipos que ya cayeron en total (una línea por persona taparía la causa) y quienes salieron
        # de config (si no, el spider quedaría en warn para siempre).
        current = {a["slug"] for a in academicos()}
        for (persona, tipo), n in sorted(before_persona.items(), key=str):
            if tipo in SIN_ALARMA_PERSONA or tipo in fallen or persona not in current or n < DROP_MIN_BASE:
                continue
            if (now := got_persona[persona, tipo]) < n * (1 - DROP_WARN):
                warns.append(f"{persona}/{tipo}: cayó de {n} a {now} ítems respecto del run {prev.name}")

    result = {
        "spider": spider,
        "run_id": run.name,
        "status": "fail" if fails else "warn" if warns else "ok",
        "problems": fails + warns,
        "counts": dict(got),
    }
    _write(run, result)
    return result


def _write(run: Path, result: dict) -> None:
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=run, delete_on_close=False) as pending:
        json.dump(result, pending, indent=1, ensure_ascii=False)
        pending.close()
        Path(pending.name).replace(run / "quality.json")


def aceptar(spider: str, run_id: str) -> dict:
    """Marca `ok` un run en `warn` revisado a mano (caída legítima): pasa a ser base de comparación y se publica."""
    run = BRONZE / spider / run_id
    result = json.loads((run / "quality.json").read_text())
    if result["status"] != "warn":
        raise ValueError(f"solo se acepta un run en warn; {spider}/{run_id} está en {result['status']}")
    result |= {"status": "ok", "aceptado": {"en": datetime.now(UTC).isoformat(), "problemas": result["problems"]}}
    result["problems"] = []
    _write(run, result)
    logger.bind(evento="run_aceptado", spider=spider, run_id=run_id).warning("; ".join(result["aceptado"]["problemas"]))
    return result
