from . import apis, browser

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
}
