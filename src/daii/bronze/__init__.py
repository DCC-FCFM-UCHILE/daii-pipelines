from scrapy.settings import Settings
from scrapy.spiderloader import SpiderLoader


def all_spiders() -> list[str]:
    settings = Settings()
    settings.setmodule("daii.bronze.settings")
    return sorted(SpiderLoader.from_settings(settings).list())
