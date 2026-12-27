"""Constants for the BMW CarData integration."""

DOMAIN = "bavariandata"
DEFAULT_SCOPE = "authenticate_user openid cardata:api:read cardata:streaming:read"
DEVICE_CODE_URL = "https://customer.bmwgroup.com/gcdm/oauth/device/code"
TOKEN_URL = "https://customer.bmwgroup.com/gcdm/oauth/token"
API_BASE_URL = "https://api-cardata.bmwgroup.com"
API_VERSION = "v1"
DEFAULT_STREAM_HOST = "customer.streaming-cardata.bmwgroup.com"
DEFAULT_STREAM_PORT = 9000
DEFAULT_REFRESH_INTERVAL = 45 * 60  # How often to refresh the auth tokens in seconds
# A failed token refresh is retried after TOKEN_REFRESH_RETRY_DELAY seconds,
# doubling per failure up to TOKEN_REFRESH_RETRY_MAX. The ID token lives one hour,
# and a stream whose login BMW refused waits for the renewal, so the retry must not
# wait for the next regular refresh.
TOKEN_REFRESH_RETRY_DELAY = 60
TOKEN_REFRESH_RETRY_MAX = 5 * 60
MQTT_KEEPALIVE = 30
DEBUG_LOG = False
DIAGNOSTIC_LOG_INTERVAL = 30  # How often we print stream logs in seconds
BOOTSTRAP_COMPLETE = "bootstrap_complete"
REQUEST_LOG = "request_log"
REQUEST_LOG_VERSION = 1
REQUEST_LIMIT = 50  # API Quota
# How often to call the Telematic API, in seconds. Once a day: the container now
# holds the fields BMW *cannot* stream, and those change on the scale of days
# (service demands, tread wear, lifetime counters), not minutes. A 24 h cadence
# spends 1 of the 50 daily requests instead of the 36 the old 40-minute loop did,
# leaving the quota free for the fetch_* services.
# The tyre diagnosis rides the same loop on its own endpoint (one more request).
TELEMATIC_POLL_INTERVAL = 24 * 60 * 60
VEHICLE_METADATA = "vehicle_metadata"
OPTION_MQTT_KEEPALIVE = "mqtt_keepalive"
OPTION_DEBUG_LOG = "debug_log"
OPTION_DIAGNOSTIC_INTERVAL = "diagnostic_log_interval"
# Selected stream clusters (list of catalogue section slugs). When present, the
# device-code / refresh flows request granular cardata:streaming:<descriptor>
# scopes for those clusters instead of the coarse DEFAULT_SCOPE.
OPTION_STREAM_SECTIONS = "stream_sections"

# Charging-cost settings. Cost entities only exist once a mode other than
# "none" is chosen -- showing a wrong price is worse than showing none.
OPTION_PRICE_MODE = "price_mode"  # none | fixed | entity
OPTION_PRICE_FIXED = "price_fixed"  # currency units per kWh
OPTION_PRICE_ENTITY = "price_entity"  # a live price sensor (Tibber, Nordpool, ...)
OPTION_PRICE_CURRENCY = "price_currency"
# Optional wallbox energy sensor: a measured grid figure always beats the
# battery-side energy we integrate from the stream.
OPTION_GRID_ENERGY_ENTITY = "grid_energy_entity"
# Gross up battery-side energy by the AC charging losses. Defaults to 0 so we
# never dress an estimate up as a measurement.
OPTION_CHARGING_LOSS_PERCENT = "charging_loss_percent"
# Where a charge's energy came from: PV, the house battery, or the grid. Sampled
# live while the car charges, exactly like the price -- see
# ``history/energy_mix.py`` for the attribution and why it is proportional.
# Grid power, signed: positive = importing, negative = exporting. Required; the
# split cannot be honest without knowing what the house was drawing.
OPTION_GRID_POWER_ENTITY = "grid_power_entity"
# Total PV generation, in watts. Required for the same reason.
OPTION_PV_POWER_ENTITY = "pv_power_entity"
# House battery power. Optional -- a house without storage gets a two-way split.
OPTION_BATTERY_POWER_ENTITY = "battery_power_entity"
# Sign convention for the battery entity. We need "positive = discharging";
# plenty of integrations publish the opposite, and there is no way to tell from
# the state itself, so the user says which it is.
OPTION_BATTERY_POWER_INVERT = "battery_power_invert"
# What a kWh of own solar is worth, in the same currency as the tariff. Left
# empty, solar is billed at the import price (so totals keep their old meaning)
# and only the mix is new information. Set it -- usually to the feed-in tariff,
# the money given up by not exporting -- and cost becomes what the charge really
# cost you.
OPTION_PRICE_SOLAR = "price_solar"
# Where that value comes from (D#400): the import price (the default, as when
# ``price_solar`` was left empty), the fixed ``price_solar``, or an entity --
# a dynamic contract's feed-in price, which moves like the import price does.
# Without the key, a stored ``price_solar`` means "fixed", as it always did.
OPTION_PRICE_SOLAR_MODE = "price_solar_mode"
OPTION_PRICE_SOLAR_ENTITY = "price_solar_entity"
SOLAR_MODE_IMPORT = "import"
# How long recorded sessions are kept. 0 means "keep forever" (the hard
# per-VIN cap in history/store.py still applies).
OPTION_HISTORY_RETAIN_MONTHS = "history_retain_months"
DEFAULT_HISTORY_RETAIN_MONTHS = 24

# Trips (roadmap Phase 3). The work zone drives commute classification; the
# geocode toggle is off by default because it sends coordinates to OpenStreetMap.
OPTION_TRIP_WORK_ZONE = "trip_work_zone"
# The zone that is home for every car on the account (#382): HA's own Home
# unless Home Assistant runs somewhere else. Commutes, "charged at home", the
# wallbox meter, the energy mix and the tracker's ``home`` all follow it.
OPTION_HOME_ZONE = "home_zone"
DEFAULT_HOME_ZONE = "zone.home"
OPTION_TRIP_GEOCODE = "trip_geocode"
# Look up the weather along each trip from Open-Meteo (``route_weather``); off by default.
OPTION_TRIP_WEATHER = "trip_weather"
# What a trip that isn't a recognised home <-> work commute is classified as.
# Every automatic classification is a *default* the user can correct from the
# card, so labelling beats leaving drives blank -- but "unclassified" stays
# available for anyone who would rather triage each trip by hand.
OPTION_TRIP_DEFAULT_CLASS = "trip_default_class"
DEFAULT_TRIP_DEFAULT_CLASS = "private"
# How long the car may stand between two drives for both to still count as one
# commute -- the supermarket stop on the way to work. 0 turns chaining off.
# Stops shorter than the detector's own close debounce never split a drive in the
# first place, so this governs the band above it (see history/classify.py).
OPTION_TRIP_COMMUTE_GAP = "trip_commute_gap"
DEFAULT_TRIP_COMMUTE_GAP_MIN = 30
# Record the GPS track (route polyline) of each trip so a map can draw where --
# and, from the per-point timestamp, when -- the car went. Off by default and
# independent of geocoding: it is the one trip setting that persists raw
# coordinates to disk, so it stays strictly opt-in. When off, trips keep storing
# named places only -- never coordinates.
OPTION_TRIP_TRACK = "trip_track"
# How trips are detected. ``live`` follows the position stream while the car
# drives -- what every car that streams while driving needs. ``reports`` is for
# cars that report only once parked (iDrive 6 and older, discussion #56): one
# trip per vehicle report, from where the car stood at the previous one, with
# the live detectors off so the burst's position jump can't open a trip of its
# own. Per car (see ``OPTION_VEHICLES``), so a mixed account runs each car in
# the mode it needs.
OPTION_TRIP_DETECTION = "trip_detection"
TRIP_DETECTION_LIVE = "live"
TRIP_DETECTION_REPORTS = "reports"
TRIP_DETECTION_CHOICES = (TRIP_DETECTION_LIVE, TRIP_DETECTION_REPORTS)
# The route of a ``reports`` car, from a phone that rides along (an i3 sends
# nothing while driving). The phone's ``device_tracker`` gives the points; the
# optional binary sensor says when the phone is in the car -- connected over
# CarPlay, Android Auto or Bluetooth -- and its turning on marks a trip start.
# Per car, and used only with ``trip_track`` on (``phone_route.py``).
OPTION_TRIP_PHONE_TRACKER = "trip_phone_tracker"
OPTION_TRIP_PHONE_IN_CAR = "trip_phone_in_car"
# A second phone (a partner's), same pair. When both rode along, the first wins.
OPTION_TRIP_PHONE_TRACKER_2 = "trip_phone_tracker_2"
OPTION_TRIP_PHONE_IN_CAR_2 = "trip_phone_in_car_2"
# Trip-capture debug mode (diagnostic, off by default). Independent of the
# generic ``debug_log`` toggle: when on, the coordinator emits a rich, greppable
# capture of the trip detector's raw substrate (every GPS fix, the close-timer
# lifecycle, full segment batches, a per-message descriptor firehose and a
# per-trip post-mortem) and mirrors each raw MQTT batch to an NDJSON file, so a
# single test drive yields the data to design a better detector. Verbose and
# PII-heavy (raw GPS/VIN) -- meant to be switched on for a drive and back off.
OPTION_TRIP_DEBUG = "trip_debug"
# Per-car settings, stored in the options as ``{"vehicles": {VIN: {key: value}}}``.
# Only an account with more than one car writes here: a car with no entry of its
# own uses the account-wide keys, which is what a single-car account keeps
# editing -- so a second car added later starts from the settings already in use.
# Which keys may live here, and the rules, are in ``vehicle_options.py``.
OPTION_VEHICLES = "vehicles"

# Statistics backfill (roadmap Phase 4). On by default: it writes only into this
# integration's own "bavariandata:" statistic namespace, stays local, and is what
# puts charging that predates the install onto the Energy dashboard. Turning it
# off deletes the series we published.
OPTION_STATISTICS_IMPORT = "statistics_import"
DEFAULT_STATISTICS_IMPORT = True
# Remember charging locations: keep the coordinates of each charge so the card
# can put the charging places on a map. Off by default, account-wide; like
# *Record route* it writes raw coordinates to disk, and turning it off deletes
# them (``HistoryStore.forget_locations``). The places list works without it.
OPTION_CHARGE_LOCATIONS = "charge_locations"

# One REST request after a restart that interrupted a charge, to learn whether it
# is still running (see startup_refresh.py). On by default: it costs nothing
# unless a charge was actually open, and it is the only way to hear about a
# charge that ended -- or carried on silently -- while Home Assistant was down.
OPTION_REFRESH_ON_START = "refresh_on_start"
DEFAULT_REFRESH_ON_START = True
# entry.data: epoch seconds of the last such request, to space out restart loops.
LAST_STARTUP_REFRESH = "last_startup_refresh"
# When a user's "fetch now" last asked BMW: counts as asking it for the
# catch-up, never as the daily refresh it would otherwise postpone (R1).
LAST_MANUAL_FETCH = "last_manual_fetch"

# Where the car's picture comes from (Configure -> Vehicle image). "official" is
# CarData's single side view (one request). "configurator" is BMW's online
# configurator drawing the exact car as a 360-degree turntable, plus its real
# paint on the card's top-down car: no quota, but an unofficial service, so
# it is off by default (see configurator.py).
OPTION_IMAGE_SOURCE = "image_source"
IMAGE_SOURCE_OFFICIAL = "official"
IMAGE_SOURCE_CONFIGURATOR = "configurator"
DEFAULT_IMAGE_SOURCE = IMAGE_SOURCE_OFFICIAL
# The upholstery the configurator draws a car's interior in: an option code such
# as "FMAMU", picked on the screen after Vehicle image, because BMW's basic data
# has none. Always the car's own (vehicle_options.UPHOLSTERY_OPTIONS); without
# one, BMW draws its default. UPHOLSTERY_DEFAULT is that choice's form value.
OPTION_CONFIGURATOR_UPHOLSTERY = "configurator_upholstery"
# Configure -> Your car -> Car details: what a car doesn't send about itself,
# always the car's own (vehicle_options.CAR_DETAILS_OPTIONS). The battery's
# size when new, for a car that sends 0 or nothing (#381; the car's own value
# wins), and the tank's size, which turns the fuel level into litres while
# BMW's litres are stale (#240).
OPTION_BATTERY_NOMINAL_KWH = "battery_nominal_kwh"
OPTION_FUEL_TANK_L = "fuel_tank_l"
UPHOLSTERY_DEFAULT = "default"

# Dispatcher signal fired when a vehicle render is (re)cached, carrying the VIN.
SIGNAL_VEHICLE_IMAGE = f"{DOMAIN}_vehicle_image_updated"

# Home Assistant bus events fired on meaningful charging transitions so
# automations can trigger on a semantic moment rather than polling state. Each
# carries {"vin", "entry_id", ...} in its data payload.
EVENT_CHARGING_STARTED = f"{DOMAIN}_charging_started"
EVENT_CHARGING_STOPPED = f"{DOMAIN}_charging_stopped"
EVENT_CHARGING_COMPLETE = f"{DOMAIN}_charging_complete"
# Charging stopped short of the target while the cable is still in (see
# ``vehicle_triggers.charging_interrupted``).
EVENT_CHARGING_INTERRUPTED = f"{DOMAIN}_charging_interrupted"
# A charge that stopped short of its target with the cable in and stayed
# stopped past the flap debounce; ``resumed`` when it carries on inside the
# plugged-in hold. The session stays one record either way.
EVENT_CHARGING_PAUSED = f"{DOMAIN}_charging_paused"
EVENT_CHARGING_RESUMED = f"{DOMAIN}_charging_resumed"
# A trip ended inside a zone / a drive carried the car out of the zone it
# started in. Carry {"zone", "zone_entity_id"} plus the trip's figures.
EVENT_ZONE_ARRIVED = f"{DOMAIN}_zone_arrived"
EVENT_ZONE_LEFT = f"{DOMAIN}_zone_left"
# A situation (``vehicle_triggers.SITUATIONS``) began or ended: {"situation",
# "active", "since"}. The device triggers turn "began, and lasted N minutes"
# into one firing; the raw pair is there for YAML users too.
EVENT_SITUATION = f"{DOMAIN}_situation"
# The car reported a new odometer reading and it has held for a while: the
# moment an end-of-trip car's burst is complete (``vehicle_report.py``).
EVENT_VEHICLE_REPORT = f"{DOMAIN}_vehicle_report"
# A trip was recorded, wherever it ended: the trip's figures, and the zone it
# ended in or null. ``zone_arrived`` is the same moment, inside a zone only.
EVENT_TRIP_ENDED = f"{DOMAIN}_trip_ended"
# Edges the car streams (``vehicle_triggers.EdgeTracker``), each fired on a start
# and an end with {"active"}: the anti-theft alarm, preconditioning (with its
# "activity" and "error"), and each Check Control message ("message").
EVENT_ALARM = f"{DOMAIN}_alarm"
EVENT_PRECONDITIONING = f"{DOMAIN}_preconditioning"
EVENT_CHECK_CONTROL = f"{DOMAIN}_check_control"

# Bundled Lovelace card. The JS is served as a static path and auto-registered as
# a frontend resource so users don't have to add it manually.
LOVELACE_CARD_FILENAME = "bavariandata-card.js"
LOVELACE_CARD_URL = f"/{DOMAIN}/{LOVELACE_CARD_FILENAME}"
# Every file the card loads, each served beside it at /<domain>/<name>: the card
# imports its class's parts (its CARD_PARTS) and the strings of the user's
# language (its STRING_LANGUAGES) by a URL relative to its own.
LOVELACE_CARD_PARTS = (
    "overview",
    "clusters",
    "charging",
    "trips",
    "edit",
    "map",
    "stats",
    "car",
    "signed",
    "tar",
    "spin",
    "styles",
)
LOVELACE_CARD_LANGUAGES = (
    "en",
    "en-GB",
    "de",
    "fr",
    "it",
    "es",
    "nl",
    "pl",
    "pt",
    "cs",
    "sv",
    "hu",
)
LOVELACE_CARD_FILES = (
    LOVELACE_CARD_FILENAME,
    *(f"bavariandata-card-strings-{lang}.js" for lang in LOVELACE_CARD_LANGUAGES),
    *(f"bavariandata-card-{part}.js" for part in LOVELACE_CARD_PARTS),
)

HV_BATTERY_CONTAINER_NAME = "BMW CarData HV Battery"
HV_BATTERY_CONTAINER_PURPOSE = "High voltage battery telemetry"
HV_BATTERY_DESCRIPTORS = [
    # Current high-voltage battery state of charge
    "vehicle.drivetrain.batteryManagement.header",
    "vehicle.drivetrain.electricEngine.charging.acAmpere",
    "vehicle.drivetrain.electricEngine.charging.acVoltage",
    "vehicle.powertrain.electric.battery.preconditioning.automaticMode.statusFeedback",
    "vehicle.vehicle.avgAuxPower",
    "vehicle.powertrain.tractionBattery.charging.port.anyPosition.flap.isOpen",
    "vehicle.powertrain.tractionBattery.charging.port.anyPosition.isPlugged",
    "vehicle.drivetrain.electricEngine.charging.timeToFullyCharged",
    "vehicle.powertrain.electric.battery.charging.acLimit.selected",
    "vehicle.drivetrain.electricEngine.charging.method",
    "vehicle.body.chargingPort.plugEventId",
    "vehicle.drivetrain.electricEngine.charging.phaseNumber",
    "vehicle.trip.segment.end.drivetrain.batteryManagement.hvSoc",
    "vehicle.trip.segment.accumulated.drivetrain.electricEngine.recuperationTotal",
    "vehicle.drivetrain.electricEngine.remainingElectricRange",
    "vehicle.drivetrain.electricEngine.charging.timeRemaining",
    "vehicle.drivetrain.electricEngine.charging.hvStatus",
    "vehicle.drivetrain.electricEngine.charging.lastChargingReason",
    "vehicle.drivetrain.electricEngine.charging.lastChargingResult",
    "vehicle.powertrain.electric.battery.preconditioning.manualMode.statusFeedback",
    "vehicle.drivetrain.electricEngine.charging.reasonChargingEnd",
    "vehicle.powertrain.electric.battery.stateOfCharge.target",
    "vehicle.body.chargingPort.lockedStatus",
    "vehicle.drivetrain.electricEngine.charging.level",
    "vehicle.powertrain.electric.battery.stateOfHealth.displayed",
    "vehicle.vehicleIdentification.basicVehicleData",
    "vehicle.drivetrain.batteryManagement.batterySizeMax",
    "vehicle.drivetrain.batteryManagement.maxEnergy",
    "vehicle.powertrain.electric.battery.charging.power",
    "vehicle.drivetrain.electricEngine.charging.status",
    # The tank, in litres and in percent. Both can stream, but some cars send
    # only one of them, or neither when it isn't ticked in Data Selection
    # (#385); the daily fetch brings them anyway. An EV answers null, which
    # creates nothing.
    "vehicle.drivetrain.fuelSystem.level",
    "vehicle.drivetrain.fuelSystem.remainingFuel",
]

# Response shapes for the mapping, telematic and basic-data endpoints are
# documented in docs/reference/customer-api.swagger.json (BMW's own schema).


# --- evcc / wallbox bridge -------------------------------------------------
# Publish the car's live state onto Home Assistant's own MQTT broker so a charge
# controller (evcc, openWB, a Node-RED flow) can read the state of charge we get
# for free off BMW's stream instead of polling a rate-limited vendor API. Off by
# default: it puts the VIN and the car's state on a broker other things can read,
# which is the user's call to make, not ours.
OPTION_BRIDGE_ENABLED = "bridge_enabled"
# Topic root. Everything lands under "<prefix>/<vin>/..." -- see evcc.py, which
# owns the layout and normalizes whatever the user types.
OPTION_BRIDGE_PREFIX = "bridge_topic_prefix"
DEFAULT_BRIDGE_PREFIX = "bavariandata"
# Publish retained, so a charge controller that starts (or reconnects) after us
# has the SoC immediately instead of waiting for the car to say something next --
# which, on a parked car, can be hours. Overridable because a few brokers are
# configured to refuse retained messages.
OPTION_BRIDGE_RETAIN = "bridge_retain"
DEFAULT_BRIDGE_RETAIN = True
# Share a car's whole stream on the same broker (``stream_share.py``), for apps
# that would otherwise need a stream of their own -- and BMW allows one per
# account. Per car, beside the evcc switch, and off by default for the same
# reason: it puts the car's state on a broker other things can read.
OPTION_BRIDGE_STREAM = "bridge_stream_enabled"
# Keep the position (and the navigation destination) out of the shared stream.
# Account-wide, and on by default: coordinates leave the house only on purpose.
OPTION_BRIDGE_STREAM_HIDE_POSITION = "bridge_stream_hide_position"
DEFAULT_BRIDGE_STREAM_HIDE_POSITION = True

# Send a car's live state to ABRP (A Better Routeplanner; ``abrp.py``), so its
# route plans start from the real battery. Always stored under the car's VIN,
# even on a single-car account: the token belongs to the car saved in the ABRP
# app, and a car added later must not inherit it. Off by default, and the
# position only with a switch of its own: both send data out of the house.
OPTION_ABRP_ENABLED = "abrp_enabled"
OPTION_ABRP_TOKEN = "abrp_token"
OPTION_ABRP_POSITION = "abrp_position"
# The user's own telemetry API key, account-wide, for when the one shipped with
# a release stops working. Empty means the shipped key.
OPTION_ABRP_API_KEY = "abrp_api_key"

# Log each car's finished charges in Spritmonitor.de, a fuel and charging
# logbook (``spritmonitor.py``): one entry per plug-in, sent once the cable is
# out. Always stored under the car's VIN, like ABRP: the token and the logbook
# vehicle belong to one car, and a car added later must not inherit them.
OPTION_SPRITMONITOR_ENABLED = "spritmonitor_enabled"
OPTION_SPRITMONITOR_TOKEN = "spritmonitor_token"
# The Spritmonitor vehicle and its electricity tank, picked from the user's account.
OPTION_SPRITMONITOR_VEHICLE = "spritmonitor_vehicle"
OPTION_SPRITMONITOR_TANK = "spritmonitor_tank"
# Kept from the pick so a send needs no lookups: the fuel sort the tank used
# last (Electricity or Green electricity), the logbook's distance unit, and the
# vehicle's label for the screen.
OPTION_SPRITMONITOR_FUELSORT = "spritmonitor_fuelsort"
OPTION_SPRITMONITOR_TRIP_UNIT = "spritmonitor_trip_unit"
OPTION_SPRITMONITOR_LABEL = "spritmonitor_label"
# When sending was switched on (ISO time): only charges that ended after it
# are sent, so switching on never floods the logbook with old ones.
OPTION_SPRITMONITOR_SINCE = "spritmonitor_since"

# A car's mileage allowance (Configure -> Mileage allowance; ``mileage.py``).
# Always stored under the car's VIN, even on a single-car account: a lease
# belongs to one car, and a car added later must not inherit it.
OPTION_MILEAGE_KIND = "mileage_kind"  # "none" | "lease" | "yearly"
OPTION_MILEAGE_START = "mileage_start"  # ISO date
OPTION_MILEAGE_END = "mileage_end"  # ISO date, lease only
OPTION_MILEAGE_ALLOWANCE_KM = "mileage_allowance_km"  # per year
OPTION_MILEAGE_START_KM = "mileage_start_km"  # odometer on the start date
# A lease's terms for km over or under the allowance (#325), lease only. Prices
# per km in the account's currency, the tolerance in km; absent = not in the contract.
OPTION_MILEAGE_EXTRA_PRICE = "mileage_extra_price"
OPTION_MILEAGE_UNUSED_REFUND = "mileage_unused_refund"
OPTION_MILEAGE_TOLERANCE_KM = "mileage_tolerance_km"

# The units values are shown in (Configure -> Units; ``units.py``). Account-wide,
# "auto" by default. Display only: everything stored stays km, litres, °C and bar.
OPTION_UNIT_DISTANCE = "unit_distance"  # "auto" | "km" | "mi"
OPTION_UNIT_FUEL = "unit_fuel"  # "auto" | "l" | "km_l" | "l_mpg_uk" | "gal_us"
OPTION_UNIT_ELECTRIC = "unit_electric"  # "auto" | "km_kwh" | "mi_kwh"
OPTION_UNIT_TEMPERATURE = "unit_temperature"  # "auto" | "c" | "f"
OPTION_UNIT_PRESSURE = "unit_pressure"  # "auto" | "bar" | "kpa" | "psi"
