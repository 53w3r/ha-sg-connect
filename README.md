# SG Connect for Home Assistant

Monitor an NGEN Star site and manage supported battery settings in Home Assistant. This community integration is independent of NGEN and uses the SG Connect cloud.

## Compatibility

- Home Assistant 2026.12.2 or newer and an SG Connect account with an NGEN Star site. Other device families and account types have not been verified.
- Home Assistant needs outbound internet access to `access.ngen.si`, `app-api.ngen.si` and `realtime.ngen.si`.
- Available entities depend on the data your site reports. NGEN can change the cloud interfaces used by this integration.

## Install and connect

1. In Home Assistant, open **Settings → Marketplace → Add from link**. Connect GitHub if prompted and add `https://github.com/53w3r/ha-sg-connect` as an integration.
2. Open **SG Connect (NGEN)** and select **Install**. Restart Home Assistant if prompted.
3. Go to **Settings → Devices & services → Add integration → SG Connect (NGEN)**. Enter your SG Connect email and password. Leave the site ID blank for an account with one NGEN Star site. For multiple sites, add each separately with its site ID.

For manual installation, copy `custom_components/sg_connect` from a release into your Home Assistant configuration directory under `custom_components`, then restart and add the integration.

## Schedule battery charging from the grid

1. In SG Connect, create or edit an active time-based schedule for your site. Choose the days, months and charging periods in the site's time zone. Multiple charging periods in one schedule are supported.
2. In Home Assistant, open **Settings → Devices & services → SG Connect (NGEN) → Configure** for that site. Select the schedule by name and save. Select **—** to clear the selection.
3. On the SG Connect device, use the **Grid charging schedule** switch. The **Charging schedule** sensor lists the periods and available targets in its attributes. The **Battery is charging** indicator shows charging from any source.

The switch changes time-based control for the whole site. Enabling requires an active schedule with charging periods only, no other active battery schedules, and SG Brain off. You can turn time-based control off even if the schedule was deleted or the selection cleared. Selecting or clearing a schedule does not change the site's operating mode.

Create and edit schedule times in SG Connect. Home Assistant can enable and disable the schedule. There is no immediate grid-charge command or editing of the schedule's times or targets in Home Assistant.

### Automations

The administrator action `sg_connect.set_charging_schedule` uses the same checks as the switch. Select the site in the action editor when multiple SG Connect entries are loaded.

```yaml
action: sg_connect.set_charging_schedule
data:
  enabled: true
```

Upgrading from an earlier local installation? Select the existing schedule once in **Configure**. The domain, entity unique IDs and action name are retained. The schedule sensor now uses its name as the state and exposes periods in the `periods` attribute.

## Entities

| Group | Data and controls |
| --- | --- |
| Live power | Solar production, home consumption, grid import and export, battery charge and discharge power, inverter and per-phase power, estimated direct solar use |
| Battery | State of charge, charging indicator, temperature, available charge and discharge power, charge limits and adjustable backup reserve (15–100%) |
| Site | Charging schedule and peak shaving switches, SG Brain status and support, grid limits, inverter diagnostics and configured relay information |

If charging cannot be enabled, check the selected schedule, other active battery schedules and SG Brain in SG Connect. Peak shaving or other vendor priorities may affect whether charging takes place. Keep your credentials, tokens and site IDs out of public issues.

## Slovenščina

V Home Assistantu dodaj **SG Connect (NGEN)** in se prijavi z računom SG Connect. V aplikaciji SG Connect nastavi dneve in ure polnjenja. V Home Assistantu odpri **Naprave in storitve → SG Connect (NGEN) → Konfiguriraj** ter izberi urnik. Stikalo na napravi upravlja časovno polnjenje za izbrano lokacijo.

<!--ha-marketplace:exclude-start-->
## Release checklist

- When ready to publish, create the public `53w3r/ha-sg-connect` repository with Issues enabled, a description and topics such as `home-assistant`, `hacs` and `ngen`.
- Confirm the MIT license, repository owner and URLs in the manifest. Verify the HACS, hassfest and test jobs after the first push.
- Test installation from a release on a separate Home Assistant instance. Publish a GitHub Release with a tag matching the manifest version, then follow the [catalog submission guide](https://contributors.home-assistant.io/marketplace/guides/catalog/).
<!--ha-marketplace:exclude-end-->
