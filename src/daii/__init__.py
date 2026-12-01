"""CLI: `daii run | serve | silver | gold | versions | diff | aceptar | logs | spiders | explorar`."""

import argparse
from pathlib import Path

from dotenv import load_dotenv

# Antes de cualquier import de daii.config: DAII_DATA (y el resto) deben verse igual en el CLI, Prefect y scrapy.
# No pisa variables ya definidas en el entorno.
load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def main() -> None:
    p = argparse.ArgumentParser(
        prog="daii",
        description="Pipeline de datos de la DAII (FCFM, U. de Chile): bronze → quality → silver → gold.",
        epilog=(
            "ejemplos:\n"
            "  daii run                    extrae las fuentes activas, evalúa y publica\n"
            "  daii run --spiders orcid    lo mismo, solo con algunos spiders\n"
            "  daii silver && daii gold    prepara una versión desde bronze y la publica\n"
            "  daii explorar               abre el explorador en http://localhost:8501"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="pipeline completo (bronze → quality → silver → gold)")
    run.add_argument(
        "--spiders",
        help="lista separada por comas, p. ej. orcid,dblp. Por defecto corren todos los spiders activos "
        "(config/fuentes_personalizadas.yaml); uno inactivo no corre aunque se nombre aquí",
    )
    serve = sub.add_parser("serve", help="deployment programado en Prefect")
    serve.add_argument("--cron", default="0 6 * * 1", help="cron en UTC (default: lunes 06:00 UTC)")
    sub.add_parser("silver", help="preparar un candidato de silver desde bronze e imprimir su build_id (no toca gold)")
    gold = sub.add_parser("gold", help="publicar en gold un candidato de silver")
    gold.add_argument("--build-id", help="versión a publicar (ver `daii versions`); por defecto, el último candidato")
    sub.add_parser("versions", help="listar las versiones de datos (manifiestos en JSON)")
    diff = sub.add_parser("diff", help="comparar dos versiones publicadas")
    diff.add_argument("anterior", help="build_id de la versión anterior")
    diff.add_argument("posterior", help="build_id de la versión posterior")
    sub.add_parser("spiders", help="listar spiders")
    sub.add_parser("explorar", help="app local para explorar bronze, silver y gold (Streamlit)")
    accept = sub.add_parser("aceptar", help="aceptar un run en warn revisado a mano (caída legítima)")
    accept.add_argument("spider", help="nombre del spider (ver `daii spiders`)")
    accept.add_argument("run_id", help="run en warn a aceptar (carpeta en data/bronze/<spider>/)")
    logs = sub.add_parser("logs", help="consultar data/logs.sqlite")
    logs.add_argument("--run-id", help="solo los registros de este run")
    logs.add_argument("--spider", help="solo los registros de este spider")
    logs.add_argument("--nivel", default="INFO", help="nivel mínimo (default: INFO)")
    logs.add_argument("--desde", help="fecha ISO en UTC, p. ej. 2026-11-01")
    logs.add_argument("--limite", type=int, default=200, help="máximo de registros (default: 200)")
    args = p.parse_args()

    if args.cmd == "explorar":  # antes de importar Prefect: la app no lo necesita
        import os
        import sys

        from daii.config import ROOT

        app = Path(__file__).parent / "explorar" / "app.py"
        os.chdir(ROOT)  # Streamlit lee .streamlit/config.toml del directorio actual
        os.execv(sys.executable, [sys.executable, "-m", "streamlit", "run", str(app)])  # Ctrl+C lo maneja Streamlit

    from daii.flows.pipeline import all_spiders, pipeline  # import diferido: Prefect tarda en cargar
    from daii.log import setup

    setup("cli", db=args.cmd != "logs")  # después de importar Prefect, que configura `logging` al cargar

    match args.cmd:
        case "run":
            pipeline(spiders=args.spiders.split(",") if args.spiders else None)
        case "serve":
            pipeline.serve(name="semanal", cron=args.cron)
        case "silver":
            from daii.versions import prepare

            print(prepare())
        case "gold":
            from daii.versions import publish

            print(publish(args.build_id))
        case "versions" | "diff":
            import json

            from daii import versions

            result = versions.versions() if args.cmd == "versions" else versions.diff(args.anterior, args.posterior)
            print(json.dumps(result, indent=2, ensure_ascii=False))
        case "spiders":
            print("\n".join(all_spiders()))
        case "aceptar":
            from daii.quality.checks import aceptar

            try:
                aceptar(args.spider, args.run_id)
            except FileNotFoundError:
                from daii.config import BRONZE

                if (BRONZE / args.spider / args.run_id).is_dir():
                    p.exit(1, f"daii: el run {args.spider}/{args.run_id} no tiene quality.json (sin evaluar).\n")
                p.exit(1, f"daii: no existe el run {args.spider}/{args.run_id} (mira data/bronze/{args.spider}/).\n")
            except (OSError, ValueError) as error:
                p.exit(1, f"daii: no se pudo aceptar el run: {error}\n")
            print(f"{args.spider}/{args.run_id} aceptado: cuenta como ok y se usará en la próxima publicación.")
        case "logs":
            from daii.log import consultar

            print("\n".join(consultar(**{k: v for k, v in vars(args).items() if k != "cmd"})))
