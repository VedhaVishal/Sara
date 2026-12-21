from . import apis, browser, extra

SOURCES = {
    "greenhouse": apis.greenhouse,
    "lever": apis.lever,
    "ashby": apis.ashby,
    "remoteok": apis.remoteok,
    "remotive": apis.remotive,
    "arbeitnow": apis.arbeitnow,
    "linkedin": browser.linkedin,
    "naukri": browser.naukri,
    "indeed": browser.indeed,
    "internshala": extra.internshala,
    "firecrawl": extra.firecrawl,      # only with an API key
    "apify": extra.apify,              # only with an API key
}
