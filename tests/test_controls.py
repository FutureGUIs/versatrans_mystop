"""Exercise the real option-update and control code with HA test doubles."""
import asyncio
import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace
import pytest
from zoneinfo import ZoneInfo
from test_protocol import FakeClient, TZ


class DeviceRegistry:
    def __init__(self):self.devices=[]
    def async_get_or_create(self,**kwargs):self.devices.append(kwargs);return SimpleNamespace(id=f'device-{len(self.devices)}',**kwargs)
REGISTRY=DeviceRegistry()


async def async_get_time_zone(name):
    """Stand-in for dt_util.async_get_time_zone: None for an unknown name."""
    try:return ZoneInfo(name)
    except (ValueError,KeyError):return None


@pytest.fixture
def controls(monkeypatch):
    def module(name, **attrs):
        mod=types.ModuleType(name);mod.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules,name,mod)
    class Error(Exception):
        def __init__(self,*args,translation_domain=None,translation_key=None,translation_placeholders=None):
            super().__init__(*args);self.translation_key=translation_key;self.translation_placeholders=translation_placeholders
    class NotReady(Exception):pass
    class Entity:pass
    class CoordinatorEntity(Entity):
        def __init__(self,coordinator):self.coordinator=coordinator
    class Coordinator:
        def __init__(self,hass,logger,**kwargs):
            self.hass=hass;self.update_interval=kwargs['update_interval']
            self.refreshes=0;self.notifications=0;self.last_update_success=False
        def async_update_listeners(self):self.notifications+=1
        async def async_request_refresh(self):
            self.refreshes+=1;self.data=await self._async_update_data()
        async def async_config_entry_first_refresh(self):
            try:self.data=await self._async_update_data();self.last_update_success=True
            except Error as exc:raise NotReady from exc
    class Store:
        def __init__(self,hass,*args):self.hass=hass;self.saved=[]
        async def async_load(self):return getattr(self.hass,'cached',None)
        async def async_save(self,data):self.saved.append(data)
        async def async_remove(self):self.hass.cache_removed=True
    module('homeassistant')
    module('homeassistant.helpers')
    module('homeassistant.components')
    module('homeassistant.const',Platform=SimpleNamespace(DEVICE_TRACKER='device_tracker',SENSOR='sensor',
        BINARY_SENSOR='binary_sensor',NUMBER='number',BUTTON='button'),EntityCategory=SimpleNamespace(CONFIG='config'))
    module('homeassistant.exceptions',ConfigEntryAuthFailed=Error,ConfigEntryError=Error,ConfigEntryNotReady=NotReady,HomeAssistantError=Error)
    module('homeassistant.helpers.aiohttp_client',async_get_clientsession=lambda hass:None)
    module('homeassistant.util')
    module('homeassistant.util.dt',async_get_time_zone=async_get_time_zone)
    module('homeassistant.helpers.update_coordinator',DataUpdateCoordinator=Coordinator,
        UpdateFailed=Error,CoordinatorEntity=CoordinatorEntity)
    module('homeassistant.helpers.device_registry',DeviceInfo=dict,async_get=lambda hass:REGISTRY)
    module('homeassistant.helpers.storage',Store=Store)
    module('homeassistant.components.number',NumberEntity=type('NumberEntity',(Entity,),{}),
        NumberMode=SimpleNamespace(BOX='box'))
    module('homeassistant.components.button',ButtonEntity=type('ButtonEntity',(Entity,),{}))
    runtime=types.ModuleType('mystop_test.runtime');runtime.__package__='mystop_test'
    source=Path(__file__).parents[1]/'custom_components/versatrans_mystop/__init__.py'
    exec(compile(source.read_text(),str(source),'exec'),runtime.__dict__)
    modules=[importlib.import_module('mystop_test.'+name) for name in ('control','number','button')]
    entry=SimpleNamespace(entry_id='test',data={'district_name':'Synthetic','timezone':'America/Detroit'},options={'scan_interval':60,'show_stale':False})
    updates=[]
    def update_entry(entry, **kwargs):
        updates.append(kwargs);entry.options=kwargs['options']
    hass=SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=update_entry))
    coordinator=runtime.PollingCoordinator(hass,entry,FakeClient())
    entry.runtime_data=coordinator
    yield runtime,modules,coordinator,updates,Error
    for name in ('control','number','button'):sys.modules.pop('mystop_test.'+name,None)


def test_editable_margins_preserve_options_and_apply_without_reload(controls):
    _,(_,number,_),c,updates,Error=controls
    before=number.PollingWindowNumber(c,'poll_before');after=number.PollingWindowNumber(c,'poll_after')
    assert before.available and after.available
    assert before.native_value==15 and after.native_value==30
    asyncio.run(before.async_set_native_value(45))
    assert before.native_value==45 and c.client.options['poll_before']==45
    assert c.entry.options['show_stale'] is False
    assert c.refreshes==1 and c.notifications==1
    # Setting the same value again changes nothing and must not refresh.
    asyncio.run(before.async_set_native_value(45))
    assert c.refreshes==1
    for value in (-1,241,2.5,float('nan')):
        with pytest.raises(Error) as exc:asyncio.run(after.async_set_native_value(value))
        assert exc.value.translation_key=='invalid_minutes'
    assert len(updates)==1


def test_account_buttons_persist_mode_and_share_control_device(controls):
    _,(_,number,button),c,_,_=controls
    start=button.PollingButton(c,'manual');stop=button.PollingButton(c,'paused')
    resume=button.PollingButton(c,'scheduled')
    for control in (start,stop,resume):
        assert control.available
        asyncio.run(control.async_press())
        assert c.entry.options['polling_mode']==control.mode
        assert c.client.options['polling_mode']==control.mode
    assert c.refreshes==3
    assert start.device_info==number.PollingWindowNumber(c,'poll_before').device_info
    assert c.data['1'].polling_status=='polling'


def test_control_platforms_add_one_shared_set(controls):
    _,(_,number,button),c,_,_=controls
    c.entry.runtime_data=c;added=[]
    asyncio.run(number.async_setup_entry(c.hass,c.entry,added.extend))
    asyncio.run(button.async_setup_entry(c.hass,c.entry,added.extend))
    assert len(added)==5
    assert len({x._attr_unique_id for x in added})==5


@pytest.mark.parametrize('login_works',[False,True])
def test_cached_setup_keeps_live_entities_failed_and_retries(controls,monkeypatch,login_works):
    from test_protocol import account
    from mystop_test.cache import account_snapshot
    from mystop_test.api import ApiError
    runtime,_,original,_,_=controls
    class Offline(FakeClient):
        async def request(self,path,body=None,*,login=False):
            self.calls.append((path,body,login))
            if login and login_works:return account()
            raise ApiError('API unavailable','connection_error')
    offline=Offline()
    async def create(hass,data,tz):return offline
    monkeypatch.setattr(runtime,'create_client',create)
    monkeypatch.setattr(runtime,'remove_retired_entities',lambda *args:None)
    hass=original.hass;hass.cached=account_snapshot(account(),TZ)
    forwarded=[]
    async def forward(entry,platforms):forwarded.extend(platforms)
    hass.config_entries.async_forward_entry_setups=forward
    entry=original.entry
    entry.async_on_unload=lambda callback:None
    # HA warns on reauth when an entry has an update listener; never add one.
    def no_listener(callback):raise AssertionError('update listener registered')
    entry.add_update_listener=no_listener
    assert asyncio.run(runtime.async_setup_entry(hass,entry)) is True
    assert entry.runtime_data.last_update_success is False
    assert entry.runtime_data.data['1'].position is None
    assert entry.runtime_data.data['1'].afternoon=='15:36'
    assert entry.runtime_data.client.sid is None
    assert 'MatchedBusData' not in entry.runtime_data.client.account['Students'][0]
    # A failed vehicle request is not retried while constructing offline data.
    assert sum(not login for _,_,login in offline.calls)==(1 if login_works else 0)
    assert 'button' in forwarded and 'number' in forwarded
    school=REGISTRY.devices[-1]
    assert school['config_entry_id']==entry.entry_id and school['name']=='Synthetic'
    assert school['identifiers']=={('versatrans_mystop','test_account')}
    # Student devices link to the school by registry id, not by identifier.
    assert entry.runtime_data.school_device_id==f'device-{len(REGISTRY.devices)}'
    asyncio.run(runtime.async_remove_entry(hass,entry))
    assert hass.cache_removed


def test_start_polling_returns_to_schedule_after_three_hours(controls):
    from datetime import timedelta
    from test_protocol import NOW
    _,(_,_,button),c,_,_=controls
    start=button.PollingButton(c,'manual')
    asyncio.run(start.async_press())
    assert c.entry.options['manual_until']==(NOW+timedelta(hours=3)).isoformat()
    assert start.extra_state_attributes['manual_until']==c.entry.options['manual_until']
    c.client.now=lambda:NOW+timedelta(hours=2,minutes=59)
    asyncio.run(c.async_request_refresh())
    assert c.entry.options['polling_mode']=='manual'
    c.client.now=lambda:NOW+timedelta(hours=3)
    asyncio.run(c.async_request_refresh())
    assert c.entry.options['polling_mode']=='scheduled' and c.entry.options['manual_until'] is None
    assert c.client.options['polling_mode']=='scheduled'
    assert start.extra_state_attributes=={'polling_mode':'scheduled','manual_until':None}
    # Stop and Resume clear any timer; pressing Start again restarts it.
    asyncio.run(button.PollingButton(c,'paused').async_press())
    assert c.entry.options['manual_until'] is None


def test_manual_mode_from_older_version_gets_a_timer(controls):
    from datetime import timedelta
    from test_protocol import NOW
    _,_,c,_,_=controls
    c.entry.options={**c.entry.options,'polling_mode':'manual'}
    asyncio.run(c.async_request_refresh())
    assert c.entry.options['polling_mode']=='manual'
    assert c.entry.options['manual_until']==(NOW+timedelta(hours=3)).isoformat()


def test_controls_live_on_the_school_device(controls):
    _,(_,number,button),c,_,_=controls
    for entity in (button.PollingButton(c,'manual'),number.PollingWindowNumber(c,'poll_before')):
        info=entity.device_info
        assert info['identifiers']=={('versatrans_mystop','test_account')}
        assert info['name']=='Synthetic' and info['model']=='School'


def test_setup_rejects_a_timezone_home_assistant_cannot_resolve(controls):
    runtime,_,original,_,Error=controls
    entry=original.entry;entry.data={**entry.data,'timezone':'Not/AZone'}
    with pytest.raises(Error) as exc:asyncio.run(runtime.async_setup_entry(original.hass,entry))
    assert exc.value.translation_key=='invalid_timezone'
    assert exc.value.translation_placeholders=={'timezone':'Not/AZone'}
