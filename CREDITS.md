# Credits

- Coastlines, borders, rivers, lakes, cities and sea names: [Natural Earth](https://www.naturalearthdata.com), public domain. Files used from `github.com/nvkelso/natural-earth-vector`: `ne_10m_admin_1_states_provinces`, `ne_10m_lakes`, `ne_10m_rivers_lake_centerlines`, `ne_10m_geography_marine_polys`, `ne_10m_populated_places` (saved as `places_full.geojson`), `ne_10m_populated_places_simple`; the sea names file is saved as `marine.geojson`.
- Ground colours: NASA Earth Observatory, Blue Marble Next Generation, July 2004 (saved as `bluemarble.jpg`).
- Heights and sea floor: NOAA ETOPO1 (saved as `etopo1.zip`). doi:10.7289/V5C8276M
- People, GDP, manufacturing, military spending and armed forces: World Bank, World Development Indicators (with military figures from SIPRI and IISS), CC BY 4.0, rounded and partly replaced by estimates in `tools/step8_nations.py`. Saved as `wb/<indicator>.json`.
- Flags: [flagcdn.com](https://flagcdn.com) (Flagpedia), public domain images, 160 pixels wide, saved as `flags/<code>.png`.
- Fonts: Alegreya and Alegreya SC (Huerta Tipográfica), Barlow Semi Condensed (The Barlow Project Authors), SIL Open Font License, see `data/fonts`.

The provinces, the states, the pictures on the focuses and the table behind them were made for this game (Blender, `tools/blender_focus.py`). No files from Hearts of Iron IV are included; only the country colours match it.
