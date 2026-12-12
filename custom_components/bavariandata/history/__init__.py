"""Persistent vehicle history: the records BMW and Home Assistant both forget.

BMW's app keeps no usable detail and Home Assistant's recorder purges after ten
days, so charging sessions, trips, the odometer log and the vehicle reports are
kept here instead, derived from the MQTT stream at no REST-quota cost.

Every module is Home Assistant-free, so the maths is unit-testable without an
HA install, except ``store`` (the one ``Store`` behind it all) and
``backfill`` (the recorder's statistics). Import from the modules themselves;
this package re-exports nothing.
"""
