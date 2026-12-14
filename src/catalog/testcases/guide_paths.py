"""Expected public links, independent of URL resolver and slug converter."""
HUBS = {'': '/secmeler/', '/ru': '/ru/podborki/', '/en': '/en/collections/'}
GUIDES = {
    'baku-with-kids': {'': 'usaqla-bakida', '/ru': 'baku-s-detmi', '/en': 'baku-with-kids'},
    'sport': {'': 'idman', '/ru': 'sport', '/en': 'sport'},
    'parks': {'': 'parklar', '/ru': 'parki', '/en': 'parks'},
    'museums': {'': 'muzeyler', '/ru': 'muzei', '/en': 'museums'},
    'play-centers': {'': 'oyun-merkezleri', '/ru': 'igrovye-centry', '/en': 'play-centers'},
}


def guide_path(prefix, slug=None):
    if slug is None:
        return HUBS[prefix]
    return HUBS[prefix] + GUIDES[slug][prefix] + '/'
