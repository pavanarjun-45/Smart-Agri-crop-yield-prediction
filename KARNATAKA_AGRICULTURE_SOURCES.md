# Karnataka Agriculture Reference Sources

## University of Agricultural Sciences Raichur

The [UAS Raichur Package of Practices index](https://uasraichur.karnataka.gov.in/319/Package%20of%20Practices-%20Agriculture/en) is published on the University of Agricultural Sciences Raichur website under the Government of Karnataka domain. It lists crop-specific PDFs and a soil-test-based fertilizer-use PDF.

The application currently links these listed crop guides:

- [Paddy](https://uasraichur.karnataka.gov.in/storage/pdf-files/7-40%20Paddy.pdf)
- [Jowar](https://uasraichur.karnataka.gov.in/storage/pdf-files/41-52%20Jowar%20-yr.pdf)
- [Maize](https://uasraichur.karnataka.gov.in/storage/pdf-files/53-65%20Maize-%20Irrigation%20&%20dry%20land.pdf)
- [Wheat](https://uasraichur.karnataka.gov.in/storage/pdf-files/73-82%20Wheat-1.pdf)
- [Soil-test-based chemical fertilizer use](https://uasraichur.karnataka.gov.in/storage/pdf-files/280-285%20Soil%20Test.pdf)

The application links to the official documents but does not copy their
recommendations into a model or interpret them. The index does not show
publication dates for these PDFs. Users must confirm the document's currency
and applicability to their district and conditions with a local KVK or
agricultural extension officer.

## Explicitly unsupported capabilities

The supplied `yield_df.csv` contains area, crop, year, yield, rainfall,
pesticide-use, and temperature columns; it does not contain district-level
coverage, soil measurements, or sowing/harvest calendar fields. There is no
validated crop-suitability model or verified district-specific crop calendar
in the project.

Consequently:

- Crop Recommendation is a reference lookup only; it does not rank or select
  crops for a farm.
- Soil Analysis links to the university's soil-test reference; SmartAgri
  computes no soil score or fertilizer dose.
- Crop Calendar is a browser-scoped personal planner. Farmers enter their own
  dates and activities; SmartAgri does not generate planting windows, crop
  stages, or harvest dates. Its UAS links are references, not verified
  district-by-season schedules.

Do not add automatic calendar guidance until the application has current,
validated Karnataka regional data and tests for the resulting guidance.
