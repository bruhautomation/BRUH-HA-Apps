# BRUH Garden

## Setting up

1. Install the add-on and start it. **Garden** appears in the sidebar.
2. Restart Home Assistant once, so it loads the `bruh_garden` integration the
   add-on just installed.
3. Under **Settings → Devices & services**, BRUH Garden is waiting under
   *Discovered*. Press **Add**. The sensors, services and cards are now there.

The first start loads the product and label catalog. Your own crops,
varieties, sprays, harvests and stock start empty: add crops and their
varieties on the **Crops** page and the products you own under **Products ›
Your stock**.

A new crop starts on **As needed**, which Today never shows as due. On the
crop's page, under **Protection coverage**, set Fungicide and Insecticide to
**Monitored** for the crops you spray on a schedule.

Growth stages follow the usual dates for USDA zones 7b–8a in North Carolina,
moved six months south of the equator. When a tree or berry of yours blooms
earlier or later, set its bloom stage on the variety that day: insecticides are
blocked while any crop is in bloom, and BRUH Garden goes by the stage. The
calendar gives a bloom only to apples and pears, stone fruit, berries, grapes
and pawpaw. Squash, beans and other vegetables are never counted as in bloom
unless you set it, so look for bees before you spray them.

For a dormant spray, Today, Weather and Spray name the first suitable day that no
freeze follows that night. When every suitable day is followed by one, the same
sentence says so and how cold it gets.

When you log a spray with a product that is not in **Your stock**, BRUH Garden
asks what to do: use a product you do have, offered when the name is alike and
the active ingredients are the same, add this one as a full container, or log
the spray and leave the stock as it is. **Cancel** saves nothing.

## Coming from GardenRX

BRUH Garden is GardenRX under a new name, and a separate app in the store. Leave
GardenRX installed and running while you install BRUH Garden: the first start
copies your whole garden over, compares every row, and only then opens. If
GardenRX is stopped, BRUH Garden waits for it, and its log says so. After one
restart of Home Assistant the sensors move over with their history.

Check your harvests and sprays, log new ones only in BRUH Garden, and then
uninstall GardenRX. Automations and dashboards that name `gardenrx.` actions or
`sensor.gardenrx_` sensors need the new names.

## Where the data is

Everything is in one file, `garden.db`, in the add-on's own data folder.
It is included in Home Assistant backups and restored with them; there is no
database server to run. An update adds to the catalog and corrects a value
BRUH Garden itself shipped wrong, only where it is still that value — a product
you edited keeps your edit.

## Location

Forecasts, rainfall and the time of day use the latitude, longitude and time
zone set in **Settings → System → General**. Turn off *Use Home Assistant's
location* to use the location built into BRUH Garden instead.

After a reboot BRUH Garden starts before Home Assistant does, so it keeps the last
location it was given and uses that until Home Assistant answers a later start.

## Sensors

| Sensor | State | Attributes the cards read |
|---|---|---|
| Harvest this year | pounds picked this calendar year | `year`, `picks`, `by_crop`, `recent` (each pick with its `id`, and its `amount` in the unit it was logged in), `crops` (with varieties, and `last_unit`, the unit last used for it), `units`, `total_value` |
| Harvest value this year | dollars, at each crop's $/lb | `year` |
| Last spray | the date | `days_ago`, `summary`, `count` (sprays that day), `products`, `crops`, `this_year`, `this_year_text`, `recent`, `queued`, `phi` |
| Queued sprays | how many | `queued` (each with its `id`) |
| Crops in a pre-harvest interval | how many | `crops` (days left, the date it clears, the product) |
| Treatments running low | how many are at 20% or less | `items` (every product in stock; `level_unsure_since` is the day of a spray that used it after its level was last set), `low_pct`, `unsure_count` (levels to check) |

A count is valued with the crop's *average weight each* and its $/lb, the same
as the Harvest page.

## Services

- **`bruh_garden.log_harvest`** — `crop` (name, or part of one, or id),
  `weight`, and optionally `variety`, `unit` (`lb`, `oz`, `kg`, `g`, `ct`),
  `date` and `notes`. A pick inside a pre-harvest interval is saved, and the
  response's `phi_warning` says so.
- **`bruh_garden.delete_harvest`** — `id`.
- **`bruh_garden.complete_queued_spray`** — `id`, and optionally
  `volume_gallons` (left out, the tank size in the app's Settings) and
  `date`. Logs the spray, removes it from the queue and
  takes what it used out of stock, exactly as **Log Spray** on the Spray page
  does.
- **`bruh_garden.delete_queued_spray`** — `id`.
- **`bruh_garden.log_spray`** — a spray that was not queued: `product` (one or
  a list, by name or id) and `crop` (one or a list) or `area` (`Orchard`,
  `Garden`, `Landscape`), and optionally `rate`, `rate_unit`,
  `volume_gallons`, `date` and `notes`. Without a rate it uses the lowest
  label maximum among those crops. `rate_unit` is one BRUH Garden can work out
  (`fl oz/gal`, `tbsp/gal`, `lb/acre`, ...); any other is refused with the
  list. A queued spray it carried out, meaning all of its crops and products,
  is cleared and what the spray used comes out of stock, as the Spray page's
  Log does. The spray is saved either way: `label_warning` says when a product
  is not labelled for a crop, when a crop has no group so its label cannot be
  checked, when the planner would have blocked the mix (in bloom, products that
  must not share a tank, chlorothalonil on peaches with fruit on the tree), and
  when a product has reached its label's season maximum. `note` names a product
  that is not in **Your stock**.
- **`bruh_garden.queue_spray`** — the same crops and products, and optionally
  `planned_date` and `notes`, with the same `label_warning`. It shows on the
  Spray page and is finished with `complete_queued_spray`.
- **`bruh_garden.adjust_inventory`** — `product`, and either `change` (above
  zero adds, below zero takes out) or `quantity` (how much is on hand). A
  product not stocked yet is added to **Your stock**, counted in `unit` or in
  the unit its label is sold in. Adding to a level that needs checking leaves
  it marked; `quantity` or taking some out clears the mark.
- **`bruh_garden.add_crop`** — `name`, and optionally `crop_group`. A crop the
  catalog knows gets its group without being told.
- **`bruh_garden.add_variety`** — `crop` and `name`.
- **`bruh_garden.log_note`** — `place`, `note`, and optionally `date`. BRUH Garden
  has no journal, so a note is kept on a place on the Garden Map (a bed, a
  tree), one dated line each, and shows in that place's Edit dialog.
- **`bruh_garden.get_harvests`** — response only: optionally `crop`, `start` and
  `end`. The harvests, newest first, with `totals` per crop and unit.
- **`bruh_garden.refresh`** — read the garden now instead of at the next poll.

Every service answers with what it did (call it with *response* in an
automation or script). A refusal — a crop nobody is called, a spray already
logged — is an error carrying the reason.

```yaml
action: bruh_garden.log_harvest
data:
  crop: Apples
  variety: Liberty
  weight: 4.5
  unit: lb
response_variable: picked
```

## Cards

The integration loads the cards on every dashboard; there is no resource to
add.

```yaml
type: custom:bruh-garden-harvest-card     # options: title, show_form, crops, recent
type: custom:bruh-garden-spray-card       # options: title, show_queue, show_phi, volume_gallons
type: custom:bruh-garden-inventory-card   # options: title, max_items, low_only
```

Each card also takes `entity:` to point at a sensor by id; without it, it
finds the BRUH Garden sensor itself.

Each card is headed with what it shows (Last spray, Harvest and the year,
Stock); `title:` replaces the heading, and `title: ""` leaves it off.

The harvest card's form starts on the unit last used for the crop you choose, or
the last unit used at all for a crop never picked.

The stock card says how many levels need checking and marks those products: a
logged spray used them and the level was not updated. Set the level in
BRUH Garden under **Products > Your stock**, or select **Level is right**.

Presses that change the record — the bin icon on a pick, **Mark sprayed** and
**Remove** on a queued spray — take two taps, the second within four seconds.

### Morph

When Morph is installed, the add-on copies the cards to `/config/morph/cards`.
In Morph's `dashboard.yaml` they are `custom:morph-bruh-garden-harvest`,
`custom:morph-bruh-garden-spray` and `custom:morph-bruh-garden-inventory`, drawn in
Morph's own colours and fonts.

## Options

- **Home Assistant integration** — install the `bruh_garden` integration.
- **Install the Morph cards** — copy the cards into Morph.
- **Use Home Assistant's location** — see *Location*.
- **Log level** — how much the add-on logs while it starts.
