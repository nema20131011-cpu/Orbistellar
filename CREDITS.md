# Credits

Orbistellar is copyright © 2026 Nema, all rights reserved, see `LICENSE.txt`. The parts below come from others and keep their own licences.

- Coastlines, borders, rivers, lakes, cities and sea names: [Natural Earth](https://www.naturalearthdata.com), public domain. Files used from `github.com/nvkelso/natural-earth-vector`: `ne_10m_admin_1_states_provinces`, `ne_10m_lakes`, `ne_10m_rivers_lake_centerlines`, `ne_10m_geography_marine_polys`, `ne_10m_populated_places` (saved as `places_full.geojson`), `ne_10m_populated_places_simple`; the sea names file is saved as `marine.geojson`.
- Ground colours: NASA Earth Observatory, Blue Marble Next Generation, July 2004 (saved as `bluemarble.jpg`).
- Heights and sea floor, also for the raised mountains: NOAA ETOPO1 (saved as `etopo1.zip`). doi:10.7289/V5C8276M
- The Moon: colours from the CGI Moon Kit of NASA's Scientific Visualization Studio (Ernie Wright, Noah Petro; Lunar Reconnaissance Orbiter Camera, NASA/GSFC/Arizona State University), saved as `moon_color.tif`; heights from the Lunar Orbiter Laser Altimeter (LOLA `ldem_64`, PDS Geosciences Node), saved as `moon_dem.img`. Public domain.
- Mars: colours from the Viking MDIM 2.1 colour mosaic (NASA/JPL/USGS, by way of NASA Mars Trek), saved as `mars_color.png`; heights from the Mars Orbiter Laser Altimeter (MOLA `megt90n000eb`, PDS Geosciences Node), saved as `mars_dem.img`. Public domain.
- Names on the Moon and on Mars: Gazetteer of Planetary Nomenclature, International Astronomical Union and USGS Astrogeology Science Center, public domain, saved as `moon_names.zip` and `mars_names.zip`.
- People, GDP, manufacturing, military spending and armed forces: World Bank, World Development Indicators (with military figures from SIPRI and IISS), CC BY 4.0, rounded and partly replaced by estimates in `tools/step8_nations.py`. Saved as `wb/<indicator>.json`.
- Flags: [flagcdn.com](https://flagcdn.com) (Flagpedia), public domain images, 160 pixels wide, saved as `flags/<code>.png`.
- Fonts: Alegreya and Alegreya SC (Huerta Tipográfica), Barlow Semi Condensed (The Barlow Project Authors), SIL Open Font License, see `data/fonts`.

The provinces, the states, the pictures on the focuses and the table behind them were made for this game (Blender, `tools/blender_focus.py` and the other `tools/blender_*.py`). No files from Hearts of Iron IV are included; only the country colours match it.
