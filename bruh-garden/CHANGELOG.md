# Changelog

## 0.4.11

### Security

- Updated a library used only to develop the app (js-yaml 4.3.3), which fixes a published security problem. The app itself is the same.

## 0.4.10

### Security

- Updated the file-matching library used by the app's build tools (minimatch 11.0.31), which fixes three published slowdown and memory problems. Nothing on the screens changes.

## 0.4.9

### Fixed

- Bonide Copper Fungicide is now shown as the liquid concentrate its rates were always for: copper octanoate 10%, EPA number 67702-2-4, Caution, and 4 hours before re-entry instead of 48. The container label also says to stay out until sprays have dried. If yours is the powder, do not use this entry. Follow the label on your package. (#3273)
- The 3-in-1 Insect, Disease & Mite Control and Bonide Fruit Tree & Plant Guard show the strengths on their labels, and Plant Guard shows Caution instead of Warning. A value you edited stays. (#3273)

## 0.4.8

### Added

- Logging a spray with a product that is not in Your stock asks what to do: use the product you have with a like name and the same active ingredients, add this one, or log it as it is. (#3249)
- Your stock points out when a past spray may have used a product you do have. (#3249)
- Today links the product to buy when a dormant spray needs something you do not have. (#3251)

### Changed

- The harvest form, in the app and on the card, starts on the unit last used for that crop, or the last unit used at all. Recent picks show the amount as you entered it. (#3248)
- Today and the Catalog say since when a stock level was not updated. (#3250)

### Fixed

- The first suitable day for a dormant spray is one no freeze follows that night. When there is none, the sentence says a freeze follows. (#3247)
- Nine products show their own EPA registration number, and Bonide Copper Fungicide's cover lasts 7 days instead of 21. A value you edited stays. (#3222)

## 0.4.7

### Changed

- No longer marked experimental in the app store.

## 0.4.6

### Added

- The Catalog has a **Combination** filter. A product with two or more active ingredients is a combination, even when both are the same kind. (#3159)
- Your stock lists what this year's sprays used that is not in it, with the last day each was used. (#3161)

### Changed

- Today names a labeled product for the dormant oil you do not have, or says the catalog has none. (#3157)
- The map draws the legend's numbers, and supports show their shape, so plants of the same color can be told apart. (#3158)
- The spray planner's Inventory & price dialog marks a stock level not updated since a spray, with **Level is right** beside it. (#3098)

### Fixed

- A forecast day's icon is what most of its water falls as, so a rainy day no longer shows a snowflake. Snow is said in words. (#3095)
- Weather and the top bar no longer say good to spray while the next spray waits, and the next spray's line says why not now. (#3097)
- The Catalog and the Stock card mark a stock level not updated since a spray, as Your stock does. A new price, size, count or unit, a bottle added or a later spray no longer clears that mark. (#3098)
- A combination product shows the resistance group of every active ingredient, and rotation counts them all. (#3156)
- Re-spray intervals come from the label, and *not on label* is said only where the label was read. (#3160)
- In Dim, product filters that are not selected are dark, as on Crops. (#3096, #3159)

## 0.4.5

### Fixed

- Moving from GardenRX uses Home Assistant's own connection to the Supervisor to clear the old app's announcement. It used a token that stops working in Home Assistant 2027.6.

## 0.4.4

### Fixed

- Spray warns of *Marginal wind* over 8 mph, where Weather turns to caution. It warned from 5 mph, while Weather said "Great to spray".
- The rate boxes in a mix show every digit. They cut off the last one.

## 0.4.3

### Changed

- The version number is beside the name at the top, on a phone too. Select it to read the changelog. It was at the bottom of the sidebar and of Settings before.

## 0.4.2

### Added

- The version and the changelog are at the bottom of **Settings**, so a phone can open them too.

## 0.4.1

### Fixed

- The app installs. 0.4.0 could not be downloaded, because its image was never published.

## 0.4.0

GardenRX is now **BRUH Garden**, and **Garden** in the sidebar. It is a new app in the store, so GardenRX does not update to it. To move:

1. Leave GardenRX installed and running, and install BRUH Garden. Its first start copies your whole garden over and compares every row before it opens.
2. Restart Home Assistant once. **Settings › Devices & services** then lists BRUH Garden in place of GardenRX.
3. Check your harvests and sprays in BRUH Garden, and log new ones only there. Then uninstall GardenRX.

### Changed

- A Home Assistant backup stops the app for a few seconds, so the garden in it is always whole.
- The integration is `bruh_garden`. Your sensors keep their history, area, names and voice exposure, and are renamed from `sensor.gardenrx_…` to `sensor.bruh_garden_…`. A sensor you gave an id of your own keeps it.
- **Check your automations, scripts and dashboards**: the old actions stop working, so `gardenrx.log_harvest` becomes `bruh_garden.log_harvest` and so on, and the renamed sensors need their new ids there.
- The cards are `custom:bruh-garden-harvest-card`, `-spray-card` and `-inventory-card`, and `custom:morph-bruh-garden-harvest`, `-spray` and `-inventory` in Morph. Cards already on a dashboard under the old names keep working.

## 0.3.3

### Added

- Your stock says when a logged spray used a product but nothing could be taken off ("Used Aug 19, level not updated"), with the level bar and a Level is right button. A bottle restocked since then shows nothing. (#3026)

### Changed

- A cold night no longer takes over Today when nothing is growing: all the cold nights ahead are one line after the winter jobs. The frost warning still appears, naming the crop to cover, when a crop frost can hurt is growing. (#3023)

### Fixed

- Harvest's Value by crop and the harvest card draw each crop's bar in proportion, so a $1 crop is shorter than a $5 one and a $30 one is clearly longer. (#3022)
- The harvest card's date button can be seen in Home Assistant's dark mode. (#3024)
- Cherries, plums and apricots are no longer told to spray for peach leaf curl, only blueberries are told about mummy berry, and black spot advice is for roses. (#3025)

## 0.3.2

### Fixed

- On Harvest, each variety's price and weight are now two separate columns that end in line with the crop's own figures. (#2919)
- Harvest's cumulative chart is now drawn to the calendar, so quiet weeks are as wide as they were long and any day can be read. (#2920)
- Today now names the first freezing night in the forecast, counts a low shown as 32° as a possible freeze, and mentions a colder night after it. (#2921)
- When BRUH Garden says to hold off spraying, it now says why, such as the wind or how soon it will rain. The warning is grey when no spray is due. (#2923)
- The Spray page now names each resting crop's dormant spray that is open or starts within a week, with its date and the first day the weather suits it. (#2922)

## 0.3.1

### Fixed

- On the Spray page, crops you have not picked no longer look selected in the dim and dark themes, and their empty tick boxes can be seen. (#2647)
- Harvest no longer lists a finished crop as Still developing, and a card with one or two crops now names them. (#2646)
- Today and Weather now name the same next spray and date, and say which day in the forecast first suits it instead of calling the date a spray window. (#2645)
- The badge on the Rainfall card now says it is about the last 30 days, so a wet month no longer seems to contradict a dry week. (#2642)
- On a first install, Home Assistant no longer logs that the BRUH Garden integration was not found. It is offered for setup after the restart. (#2797)

## 0.3.0

### Added

- **The planner warns when a product has reached its label's season maximum on a crop.** The catalog held the number and nothing read it.
- **The planner warns when it is too hot or too cold for a product in the mix**, from that product's own temperature range.
- **A spray logged or queued from Home Assistant is checked like one in the planner.** `label_warning` says when the planner would have blocked the mix or the label's season maximum is reached. The spray is still saved.
- **A crop you type in can be given its crop group**, when you add it or later on its page. Its labels, season and pre-harvest intervals come from the group, and without one the app knew none of them. Pawpaws now get theirs from the list.
- **A crop reads *Check the label* when a spray on it has no pre-harvest interval on file.** It used to read *Clear*.
- **Follow the calendar,** at the top of a variety's Set Growth Stage list, gives a stage you set by hand back to the calendar.
- **The planner blocks Daconil and Ortho MAX on stone fruit, and Bonide Eight on apples, while the fruit is on the tree.** Their labels forbid it and give no number of days.
- **A fruit crop's page says whose dates its growth stages follow**: the usual ones for USDA zones 7b–8a in North Carolina. If yours blooms earlier or later, set the stage on a variety, because insecticides are blocked by that stage.

### Changed

- **A queued spray is cleared only by a spray that did all of it.** Logging anything on one of its crops used to delete it, with its other crops and products still to do.
- **The tank size is kept with the app, not in one browser.** Every device doses for the same tank, and a spray logged from Home Assistant without a volume uses it instead of 4 gallons.
- **`log_spray` and `queue_spray` refuse a rate unit BRUH Garden cannot work out**, and name the ones it can. It was read as fluid ounces per gallon.
- **High wind is a warning in the planner.** It is the wind now, and the mix may be for tomorrow or already on the trees.
- **A combination spray counts as coverage for both halves.** A fungicide and insecticide in one bottle used to count as the fungicide only, so the crop kept asking for an insecticide.
- **Today says so when nothing is monitored.** An empty garden and one with every crop on As needed both read *All crops protected*.
- **Needs Home Assistant 2024.4 or newer.** The integration never loaded on 2024.1 to 2024.3, though the app said it would.

### Removed

- **17 bundled labels that belonged to a different pesticide are gone.** View Label on Immunox, Bonide Sulfur, Gravex 20EW and Bonide horticultural oil opened another product's label. The manufacturer, safety notes, first aid and PPE copied from other products are gone too, and the page says when PPE is not on file.

### Fixed

- **Pre-harvest intervals match the labels for the products in the Catalog tab.** Several were far too short: Bonide Fruit Tree Spray said 1 day and its label says 7 to 21, Bonide Eight said 1 and its label up to 14 on fruit, and Sevin (zeta-cypermethrin) said 3 on apples and its label says 14. Where a label differs by crop, the longest interval in the crop group is used. A spray already in your log counts the corrected days, so a crop may read *Do not harvest* after this update.
- **Rates and season limits come from the same labels.** Daconil, Ortho MAX, Immunox and Bonide Fruit Tree Spray were offered at more than their label allows on some crops, and one mix for two crop groups could go over the lower maximum.
- **Products are not offered for crops their label does not name**, such as Bonide Eight on grapes or Ortho MAX on apples.
- **The planner's weather rules work.** Sulfur in heat is blocked, and wind, rain, cold and heat are warned about. The planner never passed the forecast to its own rules.
- **Combination sprays that hold an insecticide are blocked in bloom.** Bonide Fruit Tree Spray and Fruit Tree & Plant Guard were listed as fungicides only.
- **Horticultural oil and neem oil are never mixed with captan or sulfur**, which their labels forbid, and sulfur is blocked on a crop within 14 days of oil.
- **Captan on blackberries and raspberries counts a 3-day pre-harvest interval, and the berry rate stops at 4 lb an acre.** It counted 0 days and offered up to 6 lb.
- **Soil drenches, granules and perimeter sprays are not offered as leaf sprays** in a tank mix.
- **Horticultural oil keeps to its in-leaf rate** (3 tbsp a gallon) unless every crop in the mix is dormant. The dormant rate burns leaves.
- **Crops with no varieties follow their group's season in the planner**, so a berry patch in bloom blocks insecticides too.
- **The planner offers an insecticide for a crop that is due its first one.** Today asked for it and the planner did not.
- **Log Spray on the History page dates the spray by your garden's day.** In a US evening it was dated tomorrow, and the pre-harvest interval did not show until then.
- **Log Spray on the History page takes what was used out of stock** and clears the queued spray it carried out, like the planner. A box turns the stock off for an old spray.
- **Editing a queued spray uses the label's unit and rate for a product you add**, shows both, and will not save a mix the planner blocks. An added product was saved as fluid ounces per gallon, twice the label for a tablespoon rate.
- **A spray that could not be saved says so and stays on screen.** The History dialogs closed as if it had worked, a failed edit could leave a record with no products, and the planner showed the mix as queued or logged.
- **The stock taken out matches the volume you typed.** The planner recorded your volume and deducted a full tank.
- **The crop page names the tank its dose is for.** It always said 4 gallons, whatever your tank size.
- **`log_spray` and `queue_spray` without a rate use the lowest label maximum of the crops named**, not the first crop's.
- **Editing a spray dosed per acre or per 1000 sq ft in fluid ounces shows the right unit.** The list lacked them and showed fluid ounces per gallon.
- **A product counted in `ct` is left alone when a spray is logged**, like one counted in packets.
- **The selected product can be read in the Dark theme** when editing a queued spray or a past one.
- **A running pre-harvest interval is always shown.** It was hidden, and the crop read *Clear*, for a crop with no varieties, for a variety without a known harvest window, and outside the usual harvest months.
- **Harvest windows fit gardens south of the equator.** They stayed northern, so a crop in harvest read *Still developing* and its pre-harvest interval was never shown.
- **Harvest totals and charts are this year's.** They added up every year ever logged, against one year of spray cost.
- **Picks keep their day in New Zealand and other places twelve hours or more ahead of UTC.** They showed a day late, and a 31 December pick counted in the new year.
- **A product's *Used this season* counts this year's sprays on one crop**, and names the crop nearest its label maximum. It counted every spray ever logged on every crop.
- **A crop without varieties is no longer called Ornamental** on the Crops page.
- **The forecast stays yours after a reboot.** BRUH Garden starts before Home Assistant does, and used its built-in location and time zone in North Carolina until the next restart. It now keeps the last location Home Assistant gave.
- **Missing rain history is no longer read as a drought.** When the rain service refused, Weather said *Drought* and *Water now*, and rain on a spray was not counted. Rain now comes with the forecast, and Today says so when neither could be read.
- **Undo on the garden map keeps to the map you are looking at.** After switching maps, undo deleted what was on the open one and put the other map's elements there.
- **A change that was not saved says so.** The garden map, the crop page and the stock list closed their dialogs and said nothing when a save failed. Each now shows the error and keeps what you typed.
- **Merging elements on the map keeps their notes,** and duplicating a merged element keeps its shape. The notes were lost, and the copy became a plain rectangle.
- **A growth stage you set by hand ends with its season.** Bloom set in April still said *in bloom, no insecticide* in July and until late autumn. It now holds while the stage could last (30 days for bloom) and then the calendar takes over.
- **The harvest card logs on today's date.** On a tablet left open, it kept the day the dashboard was opened on and logged every later pick there.
- **The pest guide no longer gives pre-harvest days that contradict the label.** It gave Sevin's days for an ingredient the Sevin in the product list does not contain. The days now come only from the product's own label, and the peach leaf curl advice no longer suggests mixing copper with sulfur, which harms the tree.
- **See treatments in the pest guide opens the products labelled for that crop.** It searched for one ingredient, and often found nothing.
- **Treatment history on the crop page gives the real number of sprays.** It never counted past five.
- **Weather no longer says *Zone 7b* for every garden.**
- **A year-round herb such as rosemary counts as in season all year.** Its harvest window was not understood.
- **The Spray history's rain since a spray is right when filtered by area.** It missed a later spray the filter had hidden.
- **Log Harvest starts on the unit you last used for that crop.** It always started on lb.
- **Log Harvest waits for a date.** With the date emptied the button did nothing.
- **A map element keeps the crop you choose for it.** A crop without varieties, or with *No specific variety*, was saved as a plain planting bed.
- **The map's template editor offers the types the map has.** Four of its seven were unknown to the map. The legend under the map now lists beds too.
- **Today and Weather keep up on a screen left open.** They read again every 15 minutes, and when you come back to them. A wall tablet showed the day it was opened on.
- **Undo after removing a queued spray keeps its planned date.**
- **The harvest sensors start a new season on 1 January in Home Assistant's statistics.** The new year was counted as minus the whole last season.
- **The harvest card shows the unit you chose for its sensor.** It wrote lb after a figure in kg.
- **An app reinstalled from another repository is followed.** It has a new address, and Home Assistant refused the news of it, so the sensors stayed unavailable.

## 0.2.35

### Security

- **The page takes a change only from Home Assistant's sidebar.** Another app on the same machine could reach the page directly; now it may at most look at it. Nothing changes for you: the sidebar, the dashboard cards and the actions work as before.

## 0.2.34

### Fixed

- The dashboard cards no longer show "Custom element doesn't exist" on some page loads. They now wait for Home Assistant's page to start before they register, as the Boxes cards do.

## 0.2.33

### Security

- Three packages the app is built with (parse5, hono and postcss-selector-parser) move to versions that close published security holes. Nothing on screen changes.

## 0.2.32

### Fixed

- Weather no longer shows green "Good to spray" hours under "No spraying due": while nothing needs cover the spray window says when the next one opens and for which crops, and the hour-by-hour grid comes back when a crop needs spraying (#2506).
- The Harvest card's Log harvest form opens on the unit last used for that crop, or lb, instead of grams because some other crop was once weighed in grams; Crop and Amount no longer look focused before they are tapped (#2507).
- Out of season, Crops folds resting crops into one group per state ("Finished for the year 10", "Dormant 11"), each saying which crop wakes next and when, instead of a long column of near-identical rows; each group opens with a tap (#2508).

## 0.2.31

### Changed

- Redone and checked again after 0.2.30 took it out: Today's dormant-spray reminders say what you have on hand and what is missing, for example "Copper in stock · no dormant oil" (#2423).
- Redone: the Inventory level bars show a handle you can drag, and the instruction is above the first product (#2424).
- Redone: the Harvest card's unit box starts on the unit you last used for that crop, or for any crop (#2426).
- Redone: Garden legend names start with a capital, and trellises, cages and spacers are listed under "Supports" (#2427).

### Fixed

- Redone: a Today reminder to start seeds no longer also calls the same crop finished for the year (#2425).
- Today says nothing about stock when the inventory cannot be read, instead of saying none is on hand (#2423).
- Garden legend names that start with a capital of their own, such as "eBay planter", are no longer changed (#2427).

## 0.2.30

### Removed

- Reverted the changes of 0.2.29 for now: the development loop's own monitor found that the run which made them wrote a scratch file under a test file name, which its rules forbid. They are being redone and checked again (#2423, #2424, #2425, #2426, #2427).

## 0.2.29

### Changed

- Today's dormant-spray reminders say what you have on hand and what is missing, for example "Copper in stock · no dormant oil" (#2423).
- The Inventory level bars show a handle you can drag, and the instruction is above the first product (#2424).
- The Harvest card's unit box starts on the unit you last used for that crop, or for any crop (#2426).
- Garden legend names start with a capital, and trellises, cages and spacers are listed under "Supports" (#2427).

### Fixed

- A Today reminder to start seeds no longer also calls the same crop finished for the year (#2425).

## 0.2.28

### Changed

- On a phone the header no longer carries the theme picker; it is in Settings › Appearance (the gear), and the header shows the BRUH Garden name (#2344).
- Today's "While the garden rests" rows lead with the next job and its date, say each crop's state once, and no longer mix two crops' sentences (#2348).

### Fixed

- Your stock colours a product red only at the same low line (20% or less) the stock sensor and card use; there is no amber band for a half-full bottle (#2345).
- A liquid the catalog sized as a bare "oz" is sized in fl oz and stocked in bottles; stock kept for a catalog liquid by weight is moved to fluid ounces once (#2346).
- The Harvest card says how many crops it leaves out under the rows it shows, with their weight (#2347).

## 0.2.27

### Fixed

- Today's off-season card names the next spray and when it starts, instead of saying nothing needs spraying until spring while a spray is due (#2259).
- The 3-day spray window says why amber Caution hours are amber, with their hours, next to the Hold reasons (#2260).
- The header pill and the rating badges say the spray state in plain words, such as "too dark to spray" (#2261).
- Products › Catalog lists every product in Your stock, with its In stock badge, even when it is not one of the curated products (#2262).
- The sidebar footer shows the version of the add-on that is running, taken from the build (#2263).

## 0.2.26

### Changed

- The app's page link in the Home Assistant app store and the integration's Documentation link now open its overview on bruhautomation.com (https://www.bruhautomation.com/bruh-garden/) instead of its folder on GitHub.

## 0.2.25

### Fixed

- The theme buttons have names: each says what it is (Auto, Light, Dim, Dark) to a screen reader and on hover, the selected one shows its name, and Settings › Appearance names all four; the theme once called Medium is shown as Dim, with the same stored setting (#2151).
- A product's pack size is shown the same way on Catalog, the product page and Your stock: a metric size is converted to the unit the stock uses and rounded to one decimal (a bottle saved as 473.176 mL reads 16 fl oz everywhere), and a size printed in US units is shown as printed (#2152).
- When nothing needs cover, Weather shows a quiet "No spraying due" note instead of a green call to spray, and Tank no longer adds the next good spray window (#2153).
- A freeze row names the day its low falls on ("Freeze early Sunday, Dec 20"), so its low matches that day's forecast card (#2154).
- While the garden rests, each row's title names only its crops; their states and advice are in the body (#2155).

## 0.2.24

### Changed

- The 0.2.23 changes (#2151–#2155) are taken back for now because the way they were made broke a rule of the development loop; they come back in the next release, redone.

## 0.2.23

### Fixed

- The theme buttons have names: each says what it is (Auto, Light, Dim, Dark) to a screen reader and on hover, the selected one shows its name, and Settings › Appearance names all four; the theme once called Medium is shown as Dim, with the same stored setting (#2151).
- A product's pack size is shown the same way on Catalog, the product page and Your stock, in the unit the stock uses and rounded to one decimal, so a bottle saved as 472.88 mL reads 16 fl oz everywhere (#2152).
- When nothing needs cover, Weather shows a quiet "No spraying due" note instead of a green call to spray, and Tank no longer adds the next good spray window (#2153).
- A freeze row names the day its low falls on ("Freeze early Sunday, Dec 20"), so its low matches that day's forecast card (#2154).
- While the garden rests, each row's title names only its crops; their states and advice are in the body (#2155).

## 0.2.22

### Security

- The app takes semver's security update, and its build tooling takes the updates for minimatch and vite.

## 0.2.21

### Fixed

- Spray coverage, History and the spray-window timeline read the forecast's hours on the garden's clock, and a spray counts rain from when it was logged that day, so a spray logged after an evening shower is no longer called washed off by that shower (#2084).
- Pre-harvest intervals count days on the garden's calendar, so on a US evening an interval ending tomorrow is no longer shown as already over; a crop's harvest season changes month on the garden's calendar too (#2084).
- Dates such as "applied Dec 15" show the same day in every browser instead of the day before in the Americas (#2084).

## 0.2.20

### Changed

- Product catalog cards for products you have in stock carry an "In stock" mark with how much is left (#2060).
- On Harvest, Log Harvest sits beside the season total, so a phone shows it on the first screen (#2063).

### Fixed

- On Today, a resting row that holds a finished crop names it in its heading ("Rosemary · Dormant / Indoor · Basil finished for the year") instead of opening with another crop's sentence (#2059).
- Weather's two rain figures say what they are: today's tile shows the rain still to come ("0.07″ more") and the Rainfall card the rain already fallen today; hours are read on the garden's clock, so rain still to come is no longer counted as fallen, in Rainfall or in spray coverage (#2061).
- Blackberries, cherries, grapes and kale are drawn in lighter shades so their icons and harvest bars stand out on the card in every theme (#2062).

## 0.2.19

### Changed

- With every crop dormant or finished, Today's headline says the garden is resting instead of "All crops protected", and names a dormant-season job as optional only once its weeks have begun (#1959).
- The Harvest picks log shows the newest 30 picks with a Show more button, so the screen draws quickly on a laptop with hundreds of picks (#1961).
- The Catalog's "Labeled for my crops" filter is folded and names the crop chosen, so products show on a phone without scrolling (#1962).

### Fixed

- Rest-season advice is dated against each crop's own spring ("start basil indoors from Mar 1", "dormant oil and copper from Jan 23"), and an annual at rest reads "finished for the year" on Today as it does on Crops (#1960).
- The top-bar weather pill, Today and Weather show the same reading of sky and wind (#1963).
- The Rainfall card shows today's rain in inches next to "today" (#1964).

## 0.2.18

### Security

- The app's build tooling takes cross-spawn 7.1.2 (Dependabot's security update, #849).

## 0.2.17

### Fixed

- The Log a harvest card's fields are drawn like the rest of the card instead of as plain browser controls, a Log harvest button that cannot be pressed yet is plainly grey rather than faded, and the fields still needed are marked beside a hint that sits by the button (1796).

## 0.2.16

### Fixed

- Weather no longer says rain is coming in about no time under a clear sky: rain in hours already past today was counted as ahead, which also rated spraying poor all day. Next rain shows a real time, or none in the next three days, and the banner's rain line goes when none is due; the count leaves out the part of this hour already gone and a clock change cannot shift the label (1798).
- Today's Last pick adds up every pick from the latest day on the garden's clock, so two tomato picks the same day read as their total with the number of picks (1797).
- Harvest's off-season count uses the same rule as Crops, so the two agree (1799).
- The Stock card gives each name its own line with the amount beneath, and names wrap between words, never mid-word (1800).

## 0.2.15

### Removed

- 0.2.14's change (#904) is taken back out to be made again: the development loop's run monitor flagged how it was checked (a scratch test written in the app while fixing), so the change is redone from scratch. Until then rain timing, Last pick, the off-season count, the Log a harvest card and the Stock card go back to how they were in 0.2.13 (1796, 1797, 1798, 1799, 1800).

## 0.2.14

### Fixed

- Weather no longer says rain is coming in about no time under a clear sky: rain in hours already past today was counted as ahead, which also rated spraying poor all day. Next rain shows a real time, or none in the next three days, and the banner's rain line goes when none is due (1798).
- Today's Last pick adds up every pick from the latest day, so two tomato picks the same day read as their total with the number of picks (1797).
- Harvest's off-season count uses the same rule as Crops, so the two agree (1799).
- The Log a harvest card's fields match the card, a disabled button looks disabled, and the hint sits beside the button with the empty fields marked (1796).
- The Stock card gives each name its own line with the amount beneath, and names wrap between words, never mid-word (1800).

## 0.2.13

### Changed

- Products › Your stock: when a product is labeled for more than one area, a line under the area chips says how many are counted under each, so the chips' counts can add up to more than the list (1718).
- A stock row's amount has enough decimals to agree with its level bar and says what the size covers ("0.75 lb left of 1 lb in 1 bag", "3.2 gal left of 4 gal in 4 bottles"); the Home Assistant card reads the same (1719).

## 0.2.12

### Added

- The harvest summary Home Assistant reads gives each crop this season's spray count beside its weight, value and picks, so brAIn can say which crops took the most sprays for what they gave (1676).

### Changed

- Recent picks on the Lovelace card: Delete is a quiet bin icon that asks for a second tap, instead of a bold Delete button on every row (1622).
- Your stock shows each amount with at most one decimal and in one unit per row, in the house's US units: fluid ounces or gallons for liquids, ounces or pounds for dry products (1623).

### Fixed

- Today's hero no longer says "All clear" when a freeze is forecast within 24 hours: it shows "Freeze tonight" with the low and what to do, also when there is no hourly forecast. A freeze is named by its night ("tonight", "tomorrow night"), or "this morning" for a cold hour still ahead after dawn, never by the weekday of the dawn low (1621).
- Tank's crop tiles use the same status word as Crops for every crop (1624).

These are 0.2.8's and 0.2.9's changes, made again after 0.2.10 and 0.2.11 took them out.

## 0.2.11

### Removed

- 0.2.8's change (#853) is taken back out to be made again: the development loop's run monitor flagged how it was checked (scratch tests written during the fix), so the change is redone from scratch. Until then the freeze headline, the card's Delete, the stock amounts and Tank's crop words go back to how they were in 0.2.7 (1621, 1622, 1623, 1624).

## 0.2.10

### Removed

- 0.2.9's change (#864) is taken back out to be made again: the development loop's run monitor flagged how it was checked (scratch tests written during the fix), so the change is redone from scratch. The harvest summary goes back to the season's spray total only until then (1676).

## 0.2.9

### Added

- The harvest summary Home Assistant reads gives each crop this season's spray count beside its weight, value and picks, so brAIn can say which crops took the most sprays for what they gave (1676).

## 0.2.8

### Changed

- Recent picks on the Lovelace card: Delete is a quiet bin icon that asks for a second tap, instead of a bold Delete button on every row (1622).
- Your stock shows each amount with at most one decimal and in one unit per row, in the house's US units: fluid ounces or gallons for liquids, ounces or pounds for dry products (1623).

### Fixed

- Today's hero no longer says "All clear" when a freeze is forecast within 24 hours: it shows "Freeze tonight" with the low and what to do. A freeze is named by its night ("tonight", "tomorrow night"), worked out from the hourly forecast, not by the weekday of the dawn low (1621).
- Tank's crop tiles use the same status word as Crops for every crop (1624).

## 0.2.7

### Changed

- Tank's Plan a mix shows each crop's season state (Needs cover, Covered, Growing, Dormant, Finished), lists crops that need cover first, and says when nothing needs cover and when the next spray window is (1544).

### Fixed

- The Last spray card says "20 sprays this year", and Today shows the same count in the same words (1547).
- Weather and Today decide dark and daylight from the house's own sunrise, sunset and local time: the greeting turns to evening at sunset, a clear sky shows a moon after dark, and Today's forecast tile matches the current conditions (1546).
- Picks in the harvest log, Today and the Home Assistant card show pounds and ounces like the season totals, not grams (1545).

## 0.2.6

### Changed

- Products › Catalog: a figure the label does not give is no longer an "n/a" chip; one muted line says "REI not on label" or "Re-spray not on label" instead (1440).
- In the cloud theme, the green, amber and blue used for small text (Today's eyebrow, Weather's rain amounts, Inventory's "% left", Tank's "Select all") are lighter so they read at 4.5:1 on its grey; buttons and charts in that theme use the same lighter shades (1439).
- The Last spray card and Today's Last spray row read one shared summary, so when several sprays share the latest date both say the same thing ("2 sprays: … on 4 crops; … on Apples"); the sensor's products and crops now cover every spray on that date (1438).

### Fixed

- Harvest › Cumulative: the chart title wraps instead of being cut off on a phone, and the current month's letter in the harvest calendar uses the theme's green so it is readable (1437).

## 0.2.5

### Changed

- Grey text (subtitles, counts, tab labels, hints) and the green money and "% left" figures are readable in every theme, at least 4.5:1 against what they sit on (1354, 1357).
- The bottom bar's seven labels fit whole on a phone, and each is the screen's own title: Today, Crops, Garden, Harvest, Spray, Products, Weather (1355).
- Out of season, Today shows what matters while the garden rests (a frost warning, when each crop usually wakes and what to do then, the last spray and the last pick) and drops the watering tip while nothing is growing (1356).
- Product badges say what they are ("REI 24h", "Re-spray 10d", or "n/a") (1358).
- The spray window says why an hour or a day is on hold ("below 40°", "wind", "rain"), and at night the rating reads "Dark" rather than a good spraying score (1359).

## 0.2.4

### Fixed

- The watering advice reads the forecast: with a quarter inch or more of rain due in the next three days it says to wait for the rain, and the Today chip and the Weather card give the same advice. In real heat a "water now" stays when the rain coming is less than the soil is short (1271).
- The dashboard cards each have a heading (Last spray, Harvest, Stock), which a card's `title:` can change or remove. The calm stock card says "Nothing at 20% or less" and names the lowest, and Log harvest says what it still needs before it can log (1272).
- The 3-day spray window greys hours that are over and hours in the dark, and the banner's next opening is the grid's first green hour. Nothing says it is good to spray in the dark (1273).
- Annual crops at the end of the season read "Finished for the year" instead of "Dormant"; garlic and shallots, planted in the fall and in the ground over winter, read "Dormant". A crop with no varieties (roses, shrubs) follows its group's season, and the resting note names the crops still growing (1274).

This is 0.2.2 made again from a clean start after its revert in 0.2.3.

## 0.2.3

### Removed

- The 0.2.2 changes (forecast-aware watering advice, the spray grid's past and dark hours, card headings, crop season states) are taken back out while they are redone: the development loop's own monitor found that a reviewer of that change wrote scratch test files while checking it, and its rule is to revert and redo such a change from a clean start. They return in the next release (1271, 1272, 1273, 1274).

## 0.2.2

### Fixed

- The watering advice reads the forecast: with a quarter inch or more of rain due in the next three days it says to wait for the rain, and the Today chip and the Weather card give the same advice. In real heat a "water now" stays when the rain coming is less than the soil is short (1271).
- The dashboard cards each have a heading (Last spray, Harvest, Stock), which a card's `title:` can change or remove. The calm stock card says "Nothing at 20% or less" and names the lowest, and Log harvest says what it still needs before it can log (1272).
- The 3-day spray window greys hours that are over and hours in the dark, and the banner's next opening is the grid's first green hour. Nothing says it is good to spray in the dark (1273).
- Annual crops at the end of the season read "Finished for the year" instead of "Dormant". A crop with no varieties (roses, shrubs) follows its group's season, and the resting note names the crops still growing (1274).

## 0.2.1

### Security

- Next.js is updated from 16.4.2 to 16.4.5, a security release.

### Fixed

- The dashboard cards' Mark sprayed button and their status text are readable on Home Assistant's default theme, light and dark.

## 0.2.0

### Changed

- Every screen now sits on one page grid: the title and everything under it share the same left edge and width, and the header's search and weather line up with the page instead of drifting to the window edge on wide screens. Phones use a 16 px margin.
- One heading style for sections (and one size for page titles) replaces the five different ones, including the tiny uppercase labels on Weather, Spray and Harvest. Crop detail now shows every section as a card.
- Spacing, corner radius, text sizes and button and field heights follow the shared design standard: one set of corner radii (the crop search box now matches the product searches), nothing smaller than 12 px, 40 px buttons and fields (44 px on touch screens).
- Tablets (640-900 px wide) keep two or more columns instead of a stretched phone layout, the bottom bar now switches to the sidebar at 900 px, and Today uses the full width when only one column has content.
- Harvest picks switch to the stacked card layout below 900 px so the Value column is no longer cut off.
- The Lovelace cards (harvest, spray, stock) follow the shared card style: 16 px padding, 44 px buttons with 8 px corners, the theme's primary colour for main buttons, and an optional `title` option.

## 0.1.13

### Changed

- The Lovelace stock card says "Nothing running low · 14 in stock" when nothing is low, then lists the three lowest under "Lowest stock"; amounts stay on one line (#1164).
- Harvest: when nothing is ready, held or developing, the three zero cards become one line, e.g. "Nothing to pick or hold right now · 21 crops off season", so the season total shows without scrolling (#1163).
- Crops: on a phone the title stays on one line and the search field has its own full-width row with a readable placeholder (#1162).

### Fixed

- The rainfall card no longer shows a red DROUGHT badge for a resting garden: it uses the same resting rule as the watering advice beside it, so a dormant garden short of rain is at most "Dry", and DROUGHT appears only in the growing season (#1165).

## 0.1.12

### Changed

- Harvest, Crops, Weather and Today now share one season rule: crops that are dormant or past harvest are left out of "Still developing" and counted in one line as off season, the same way Crops shows them (#1090).
- The 7-day forecast's chip uses the same rule as the banner and says when: "Spray 3–7 pm", "Short 4–5 pm" for a window under three hours, or nothing when no spray is due (#1092).
- Each crop card on Crops is one compact row; spray lines say when the next spray is due ("Fungicide: next due Dec 3") and are left off for resting crops, with one line at the top saying what resting means (#1095).
- Log Harvest sits in the picks log's header instead of floating over the last row (#1093).

### Fixed

- A resting garden is never told "Water now": in cool weather it gets a quiet "No watering needed while the garden rests", or "Check the soil before winter" after a dry spell, and each watering card gives one instruction. Today shows a one-line rain summary that links to Weather instead of the whole card twice (#1091).
- The stock search box is 44px tall with 16px text and the sort chips 40px on a phone; the stock card colours red exactly what it counts as running low, and says where that line is (20% or less) (#1094).

## 0.1.11

### Changed

- Inventory stock cards on a phone show the whole product name (on up to two lines), the level bar and the amount left. Size, count and cost sit behind a pencil button, with fields wide enough for their full values; the area labels moved inside it too, and filtering by area stays in the chips at the top (#1017).

## 0.1.10

### Fixed

- Crop stages follow the date and the garden's own season, so a past-season crop reads Dormant in November instead of Bud Break or Green Fruit, and a stage set by hand gives way to the calendar once its season is over. "Fungicide due" and "Ready to pick" count only crops in season, a crop picked in the last two weeks still counts as ready, and the pre-harvest warning is never hidden (#1014).
- Chips, tabs, toggles and text links on a phone are at least 40px tall and wide, and "Select all" is readable (#1015).
- The hold-off card names the next good spray window with its day and time, never the hour already under way, and the Weather page gives the same answer; a crop's attention row opens a Tank mix with that crop chosen (#1016).
- The picks log on a phone is one compact row per pick that opens for editing on a tap, and its last row clears the Log Harvest button (#1018).

## 0.1.9

### Removed

- Everything in 0.1.8 is taken back out, and BRUH Garden is again as it was in 0.1.7. The development loop's transcript monitor flagged the batch that made 0.1.8: its fixer edited a test file while working, a scratch file that was never merged. The monitor's rule is to revert any batch it flags and redo it on a stronger model, so the same fixes (#1014, #1015, #1016, #1017, #1018) come back in a later release.

## 0.1.8

### Fixed

- Crop stages follow the date and the garden's own season, so a past-season annual or a resting perennial reads Dormant in November instead of Bud Break or Green Fruit. A southern-hemisphere garden reads its own season, and a stage set by hand gives way to the calendar once its season is over. "Fungicide due" and "Ready to pick" count only crops in season (#1014).
- Chips, tabs, toggles, menus and text links on a phone are at least 40px tall, and "Select all" and the green links are readable (#1015).
- The hold-off card names the next good spray window with its day and time, the Weather page gives the same answer, and a crop's attention row opens a Tank mix with that crop chosen (#1016).
- Inventory cards on a phone show the whole product name, the level bar and the amount left. Size, count and cost sit behind an edit button, with their full values (#1017).
- The picks log on a phone is one compact row per pick that opens for editing on a tap, and its last row clears the Log Harvest button (#1018).

## 0.1.7

### Fixed

- Crops resting for the season (dormant or after harvest) no longer show a red "lapsed" or count as due, and the Crops counts and Today's Needs attention agree, because both ask one rule what is due. "Fung" and "Ins" are written out as Fungicide and Insecticide (#931).
- The picks log on Harvest shows each pick as a small card on a phone instead of a table running off the right edge, and the last row clears the Log Harvest button (#930).
- The rainfall card no longer says to water now when most of the garden is resting and highs are under about 60°F, and the best spray window only ever names a time still to come (#929).
- The amber FAIR pill, "Hold off", Inventory percentages, FRAC codes and section tabs are readable in light mode (#928).
- The header's theme, search and settings buttons are 40px on a phone, and fields use 16px text so the phone no longer zooms in when one is tapped (#927).

## 0.1.6

### Security

- Updated a bundled web library (hono, used by the MCP SDK) to 4.13.18, which closes several advisories in its request validation, body limit, mounting and static-file handling.

## 0.1.5

### Fixed

- Today no longer says coverage is due, or suggests a spray, for crops that are dormant or past harvest (#654).

### Security

- Updated the bundled HTTP server library used by the MCP SDK to 2.1.6, which closes a static-path bypass advisory.

## 0.1.4

### Changed

- **An update asks for a restart only when it needs one.** The add-on log says "restart Home Assistant" only when the integration's code changed, and the cards' address now follows the file, so a card change needs only a page reload. The first update with this change still asks once.

## 0.1.3

### Added

- **Everything the panel logs can be logged from Home Assistant, voice or brAIn.** New services: `bruh_garden.log_spray` (a spray that was not queued; it clears queued sprays for the same crops and takes what was used out of stock, warning when a product is not labelled for a crop), `bruh_garden.queue_spray`, `bruh_garden.adjust_inventory` (add to, take from, or set what is on hand; a product not stocked yet is added), `bruh_garden.add_crop`, `bruh_garden.add_variety`, `bruh_garden.log_note` (a dated note on a bed or tree on the Garden Map, which now shows its notes) and `bruh_garden.get_harvests` (harvests by crop and dates, with totals). Each answers with the record it made and refuses with a sentence naming what is wrong. (#393)

### Security

- **Six vulnerable dependencies updated** (shadcn, @shadcn/registry, zod, undici, fast-uri, body-parser), within their existing ranges.

## 0.1.2

### Security

- Updated `proxy-addr` to 2.0.8 (CVE-2026-90711: an IPv4 address could be
  trusted through a mapped IPv6 subnet with a short prefix) and
  `@modelcontextprotocol/sdk` to 1.32.1 (bounded request bodies, same-origin
  redirects only).
- Updated Next.js to 16.4.2, which closes an unauthenticated remote code
  execution in its image optimizer when SVG files are served, and a denial
  of service in Server Actions.
- Updated the test tools (Vitest 4.1.12, Vite 8.3.5) and `ip-address`
  10.7.4. None of them ships in the add-on's image.

## 0.1.1

### Fixed

- The Today link (the logo and Today in the menu) opened a 404. It went to
  the panel's address with no slash at the end, which Home Assistant does
  not answer. Every page link now ends in a slash, and CI follows every link
  on every page through an ingress stand-in that answers only what Home
  Assistant answers.

## 0.1.0

### Added

- BRUH Garden as a Home Assistant add-on: the whole app — Today, Crops, Garden
  Map, Harvest, Spray, Treatments, Inventory and Weather — in the sidebar
  through ingress, behind Home Assistant's own login.
- The data lives in a SQLite file in the add-on's own `/data`
  (`garden.db`), so it is in every Home Assistant backup and needs no
  database server. The product and label catalog (256 products, their active
  ingredients, crop uses and pre-harvest intervals, crop groups, phenology
  and tank-mix rules) is loaded on first start; your crops, varieties,
  sprays, harvests and stock start empty.
- Forecasts and rainfall for Home Assistant's own location and time zone.
- A `bruh_garden` integration with sensors for this year's harvest (weight and
  value), the last spray, queued sprays, crops in a pre-harvest interval and
  treatments running low.
- Services: `bruh_garden.log_harvest`, `bruh_garden.delete_harvest`,
  `bruh_garden.complete_queued_spray`, `bruh_garden.delete_queued_spray` and
  `bruh_garden.refresh`. Each does what the panel's own button does and answers
  with what happened; a refusal is an error with the reason.
- Three cards, each for Lovelace and for Morph: harvest (this year by crop,
  recent picks, a form to log one), sprays (the last spray, crops not to
  harvest yet, queued sprays to mark done) and stock (lowest first).

### Fixed

- The theme picker saved nothing: it built the settings update and never ran
  it, so the theme reverted on the next page load.
