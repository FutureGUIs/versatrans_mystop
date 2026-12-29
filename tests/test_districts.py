import asyncio
import importlib
import sys
import types
from types import SimpleNamespace

import pytest
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from mystop_test.districts import bundled_directory, parse_directory, load_directory


def test_complete_snapshot_and_lake_orion():
    rows = bundled_directory()
    assert len(rows) == 316
    assert sum(r['url'].startswith('https:') for r in rows.values()) == 313
    lake = rows['1261']
    assert lake['url'] == 'https://mystop.lok12.org/MyStopWebAPI/'
    assert lake['school_guid'] == '32fc1664-8521-4825-a60f-d0059483b315'


def test_bad_directory():
    for payload in ([], {}, {'Clients': []}, {'Clients': [None, {'Account': 'Bad'}]}):
        with pytest.raises(ValueError):
            parse_directory(payload)


@pytest.fixture
def flow_module(monkeypatch):
    def module(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, name, m)
        return m
    class Flow:
        def __init_subclass__(cls, **kwargs): pass
        def async_show_form(self, **kwargs): return kwargs
        def async_create_entry(self, **kwargs): return kwargs
        async def async_set_unique_id(self, value): self.unique = value
        def _abort_if_unique_id_configured(self): pass
    selectors = SimpleNamespace(TextSelector=lambda x: str, TextSelectorConfig=dict,
        TextSelectorType=SimpleNamespace(PASSWORD='password'), SelectSelector=lambda x: str,
        SelectSelectorConfig=dict, SelectSelectorMode=SimpleNamespace(DROPDOWN='dropdown'))
    module('homeassistant', config_entries=SimpleNamespace(
        ConfigFlow=Flow, OptionsFlow=Flow, OptionsFlowWithReload=type('OptionsFlowWithReload', (Flow,), {})))
    module('homeassistant.core', callback=lambda x:x)
    module('homeassistant.helpers', selector=selectors)
    module('homeassistant.helpers.aiohttp_client', async_get_clientsession=lambda hass:hass.session)
    async def async_get_time_zone(name):
        try: return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError): return None
    module('homeassistant.util')
    module('homeassistant.util.dt', async_get_time_zone=async_get_time_zone)
    mod = importlib.import_module('mystop_test.config_flow')
    yield mod
    sys.modules.pop('mystop_test.config_flow', None)


def test_picker_credentials_retry_and_manual(flow_module):
    async def run():
        flow = flow_module.DistrictConfigFlow()
        flow.hass = SimpleNamespace(config=SimpleNamespace(time_zone='America/Detroit'))
        flow._districts = bundled_directory()
        flow._directory_fallback = False
        form = await flow.async_step_user({'district':'1261'})
        assert form['step_id'] == 'credentials'
        assert {str(k) for k in form['data_schema'].schema} == {'username','password','timezone'}
        captured = []
        async def validate(data):
            captured.append(data)
            return 'invalid_auth' if len(captured) == 1 else None
        flow.validate = validate
        user = {'username':' test ', 'password':'synthetic', 'timezone':'America/Detroit'}
        assert (await flow.async_step_credentials(user))['errors']['base'] == 'invalid_auth'
        result = await flow.async_step_credentials(user)
        assert result['data']['url'] == flow._districts['1261']['url']
        assert result['data']['username'] == 'test'
        assert result['title'] == 'Lake Orion Community School District'
        http = next(k for k,v in flow._districts.items() if v['url'].startswith('http:'))
        assert (await flow.async_step_user({'district':http}))['errors']['base'] == 'district_http_only'
        assert len(captured) == 2
        assert (await flow.async_step_user({'district':'manual'}))['step_id'] == 'manual'
    asyncio.run(run())


def test_directory_network_failure_falls_back(flow_module):
    class Session:
        def get(self, *args, **kwargs): raise asyncio.TimeoutError
    async def executor(func): return func()
    rows, fallback = asyncio.run(load_directory(SimpleNamespace(session=Session(), async_add_executor_job=executor)))
    assert fallback and len(rows) == 316


def test_validate_rejects_unknown_timezone_without_zoneinfo(flow_module):
    flow = flow_module.DistrictConfigFlow()
    flow.hass = SimpleNamespace(config=SimpleNamespace(time_zone='America/Detroit'))
    data = {'url': 'https://example.invalid/MyStopWebAPI/', 'school_guid': 'test',
            'username': 'test', 'password': 'synthetic', 'timezone': 'Not/AZone'}
    assert asyncio.run(flow.validate(data)) == 'invalid_timezone'


def test_integration_never_builds_zoneinfo_itself():
    """ZoneInfo() can block the event loop; use dt_util.async_get_time_zone."""
    from pathlib import Path
    root = Path(__file__).parents[1] / 'custom_components' / 'versatrans_mystop'
    offenders = [p.name for p in root.glob('*.py')
                 if 'from zoneinfo' in p.read_text() or 'import zoneinfo' in p.read_text()]
    assert offenders == []


def test_manual_setup_assumes_no_district(flow_module):
    """The URL and GUID have no default, so credentials can only go where the user says."""
    import voluptuous as vol
    from mystop_test import const
    assert not any(hasattr(const, name) for name in ('DEFAULT_URL', 'DEFAULT_SCHOOL', 'DEFAULT_TIMEZONE'))

    async def run():
        flow = flow_module.DistrictConfigFlow()
        flow.hass = SimpleNamespace(config=SimpleNamespace(time_zone='America/Chicago'))
        flow._districts = bundled_directory()
        flow._directory_fallback = False
        form = await flow.async_step_user({'district': 'manual'})
        assert form['step_id'] == 'manual'
        keys = {str(k): k for k in form['data_schema'].schema}
        for name in ('url', 'school_guid', 'username'):
            assert keys[name].default is vol.UNDEFINED
            assert not (keys[name].description or {}).get('suggested_value')
        # Only the timezone is pre-filled, from Home Assistant's own setting.
        assert keys['timezone'].description['suggested_value'] == 'America/Chicago'
        assert keys['timezone'].default is vol.UNDEFINED
        assert {'example_url', 'example_guid'} <= set(form['description_placeholders'])
        # Leaving the URL and GUID empty fails validation instead of filling a district in.
        with pytest.raises(vol.MultipleInvalid):
            form['data_schema']({'username': 'test', 'password': 'synthetic', 'timezone': 'America/Chicago'})

        # After an error, the form shows what the user typed, still without defaults.
        async def validate(data): return 'invalid_auth'
        flow.validate = validate
        typed = {'username': 'test', 'password': 'synthetic', 'timezone': 'America/Chicago',
                 'url': 'https://example.invalid/MyStopWebAPI/', 'school_guid': 'abc'}
        again = await flow.async_step_manual(typed)
        assert again['errors']['base'] == 'invalid_auth'
        keys = {str(k): k for k in again['data_schema'].schema}
        assert keys['url'].description['suggested_value'] == typed['url']
        assert keys['url'].default is vol.UNDEFINED
    asyncio.run(run())


def test_translations_have_no_urls_and_match():
    """hassfest rejects URLs in translation strings; examples go in placeholders."""
    import json, re
    from pathlib import Path
    root = Path(__file__).parents[1] / 'custom_components' / 'versatrans_mystop'
    strings = (root / 'strings.json').read_text(encoding='utf-8')
    assert strings == (root / 'translations' / 'en.json').read_text(encoding='utf-8')
    assert not re.search(r'https?://', strings)
    assert '{example_url}' in json.loads(strings)['config']['step']['manual']['description']


def test_options_form_reloads_through_home_assistant(flow_module):
    """Without an update listener, saved options only take effect through a reload."""
    assert issubclass(flow_module.PollingOptionsFlow, flow_module.config_entries.OptionsFlowWithReload)
