import asyncio

import pytest
from scrapy import Request
from scrapy.core.spidermw import SpiderMiddlewareManager
from scrapy.exceptions import DropItem
from scrapy.settings import Settings
from scrapy.utils.test import get_crawler

from daii.bronze.pipelines import ValidatePipeline
from daii.bronze.spiders.base import AcademicSpider


def test_spider_solo_solicita_semillas_de_fuentes_activas(tmp_path, monkeypatch):
    from daii import config

    monkeypatch.setattr(config, "FUENTES", tmp_path)
    (tmp_path / "ana.yaml").write_text("fuentes: [openalex]\n")
    (tmp_path / "beto.yaml").write_text("fuentes: [orcid]\n")
    settings = Settings()
    settings.setmodule("daii.bronze.settings")

    class SpiderPrueba(AcademicSpider):
        name = "orcid"

        async def start(self):
            for slug in ("ana", "beto"):
                yield Request(f"https://example.org/{slug}", meta={"persona": slug})

    crawler = get_crawler(SpiderPrueba, {"SPIDER_MIDDLEWARES": settings["SPIDER_MIDDLEWARES"]})
    crawler.spider = crawler._create_spider()
    middlewares = SpiderMiddlewareManager.from_crawler(crawler)

    async def solicitar():
        return [request.meta["persona"] async for request in await middlewares.process_start()]

    assert asyncio.run(solicitar()) == ["beto"]
    assert crawler.stats.get_value("daii/personas_omitidas") == ["ana"]
    assert crawler.stats.get_value("daii/personas_solicitadas") == 1


def test_save_pages_corre_despues_de_descomprimir_redirigir_y_reintentar():
    s = Settings()
    s.setmodule("daii.bronze.settings")
    base = s.getdict("DOWNLOADER_MIDDLEWARES_BASE")
    mine = s.getdict("DOWNLOADER_MIDDLEWARES")["daii.bronze.middlewares.SavePagesMiddleware"]
    # process_response va de mayor a menor prioridad: el middleware debe quedar por debajo de estos tres.
    for mw in ("HttpCompressionMiddleware", "RedirectMiddleware", "RetryMiddleware"):
        prio = next(v for k, v in base.items() if k.endswith(mw))
        assert mine < prio, mw


def test_item_invalido_se_descarta_y_cuenta():
    crawler = get_crawler(AcademicSpider)
    spider = crawler._create_spider("t")
    meta = {"persona": "x", "url": "u", "spider": "t", "run_id": "r", "scraped_at": "s"}
    pipe = ValidatePipeline()
    assert pipe.process_item({"tipo": "area", "nombre": "IA", **meta}, spider)["nombre"] == "IA"
    with pytest.raises(DropItem):
        pipe.process_item({"tipo": "area", "nombre": "IA", "campo_extra": 1, **meta}, spider)
    assert crawler.stats.get_value("daii/invalid_item/area") == 1


def test_save_pages_no_archiva_paginas_sensibles(tmp_path, monkeypatch):
    import json

    from scrapy.http import HtmlResponse, Request

    from daii.bronze import middlewares

    monkeypatch.setattr(middlewares, "BRONZE", tmp_path)
    spider = AcademicSpider(name="t", run_id="r")
    mw = middlewares.SavePagesMiddleware()
    cv = Request("https://x.cl/cv.pdf", meta={"guardar": False, "persona": "p"})
    mw.process_response(cv, HtmlResponse(cv.url, body=b"RUT 1-9", request=cv), spider)
    site = Request("https://x.cl/final", meta={"redirect_urls": ["https://x.cl/inicio"], "persona": "p"})
    mw.process_response(site, HtmlResponse(site.url, body=b"<p>hola</p>", request=site), spider)

    run = tmp_path / "t" / "r"
    private, public = (json.loads(line) for line in (run / "pages.jsonl").read_text().splitlines())
    assert (private["file"], private["sha256"]) == (None, None)
    assert [p.name for p in (run / "pages").iterdir()] == [public["file"].removeprefix("pages/")]
    assert public["url_solicitada"] == "https://x.cl/inicio"
    assert site.meta["observacion_id"] == public["observacion_id"]
