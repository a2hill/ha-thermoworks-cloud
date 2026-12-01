# ThermoWorks Cloud for Home Assistant
![GitHub branch check runs](https://img.shields.io/github/check-runs/a2hill/ha-thermoworks-cloud/main)
[![License](https://img.shields.io/github/license/a2hill/ha-thermoworks-cloud)](https://raw.githubusercontent.com/a2hill/ha-thermoworks-cloud/refs/heads/main/LICENSE)

## About
This integration allows [Home Assistant](https://www.home-assistant.io/) to pull data (temperature, battery, signal strength) from ThermoWorks Cloud connected devices.

### Supported Devices
See [Discussions - Device Interoperability](https://github.com/a2hill/ha-thermoworks-cloud/discussions/6)

## Installation

### HACS
If you have [HACS](https://hacs.xyz/) installed in your Home Assistant instance

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=a2hill&repository=ha-thermoworks-cloud&category=integration)

### Manual Installation
Copy the [custom_components/thermoworks_cloud](custom_components/) folder into the `config/custom_components` folder of your Home Assistant instance

## Usage
1. With this custom component installed into your HA instance, you will now see the ThermoWorks Cloud integration available as an integration that can be added (settings > Devices & services > Add Integration)
1. For ThermoWorks Cloud, create an API key under **Settings → Account Settings → Integrations** in the ThermoWorks Cloud web app, then enter it during setup. Existing entries will request a key through reauthentication. ETI Cloud continues to use email and password.
1. After adding the integration, you will be required to set the [scan interval](#controlling-the-scan-interval) which will tell HA how often to request new data from ThermoWorks. This can be changed later.  
    * For ThermoWorks Cloud the default is 30 seconds. Each poll is one request, and polling every 30 seconds uses 2,880 requests a day, within the free plan's limit of 3,000 a day. The shortest interval is 15 seconds, because ThermoWorks caches its answers for 15 seconds.
    * For ETI Cloud the default stays at 1,800 seconds (30 minutes).

### Controlling the Scan Interval
It may be desirable to change the scan interval based on the activity that the devices is being used for. There are two ways to change it:

1. **Manually**: Settings > Devices & services > ThermoWorks Cloud > **Configure**, then set **Scan interval (seconds)**.
1. **Programatically**: the integration creates a `number` entity named **Scan interval**, you can control this entity from automations and scripts (see [example](#example-poll-faster-during-a-cook)).

#### Tips
* Polling more often than your device sends readings to the cloud won't give you fresher data. If your device has a **Transmit Interval** sensor, it gives a rough idea of how often the device sends readings.
* Short intervals mean more requests to ThermoWorks Cloud. Consider using a fast interval only while you actually need it.
*  Scan interval is a configuration entity, so Home Assistant does not add it to auto-generated dashboards. You can still add it to a dashboard card yourself.

#### Example: poll faster during a cook
This automation polls every 15 seconds while an `input_boolean.cook_mode` helper is on and goes back to every 30 minutes when it is turned off. You can use any trigger that suits your setup instead of the helper, such as a probe temperature, a device's **Last Seen** time, or whether your gateway is on the network.

```yaml
alias: ThermoWorks - fast polling during a cook
triggers:
  - trigger: state
    entity_id: input_boolean.cook_mode
actions:
  - action: number.set_value
    target:
      entity_id: number.thermoworks_cloud_scan_interval
    data:
      value: "{{ 15 if is_state('input_boolean.cook_mode', 'on') else 1800 }}"
mode: restart
```

### Request budget
A ThermoWorks Cloud entry has diagnostic entities for its API key's daily request budget, on the same device as **Scan interval**. ThermoWorks does not report the daily count, so the integration counts each request it makes with the key, saves the count across restarts, and starts again at midnight UTC, when ThermoWorks resets it. Requests made with the same key by anything else are not counted.

| Entity | What it shows |
|---|---|
| Requests today | Requests the integration has made with the key since midnight UTC. |
| Requests remaining | The daily limit minus requests today. |
| Rate limit per day | The key's daily limit, read from ThermoWorks once a day. |
| Requests reset | When the daily count resets (midnight UTC). |
| Requests exhausted | When the remaining requests run out at the current scan interval, or the reset if they last until then. |
| Sustainable interval | The shortest scan interval whose requests last until the reset. |
| Rate limited | On while ThermoWorks answers "rate limited"; its `retry_after` attribute is how long it asked to wait. |

Rate limit per minute, Recommended poll interval, API tier and Last request are also available, disabled by default.

An automation can follow **Sustainable interval**, for example by setting **Scan interval** to it whenever it rises above the current one, so the budget lasts until the reset.

## Also
To pull data, this integration uses [python-thermoworks-cloud](https://github.com/a2hill/python-thermoworks-cloud)
