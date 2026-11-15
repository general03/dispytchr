from dispytchr.adapters.inbound.http import create_app, instrument_app
from dispytchr.bootstrap import bootstrap

_application = bootstrap()
app = create_app(
    _application.use_cases,
    sources=_application.sources,
    ids=_application.ids,
    settings=_application.http,
)
instrument_app(app, _application.tracer_provider, _application.meter_provider)
