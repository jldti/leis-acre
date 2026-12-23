# Leis do Acre

A free, public archive of the legislation of the state of Acre, Brazil, with full-text search that runs in the browser.

**Live:** https://leis.cidadaosolar.com.br

This repository contains the site generator: collection from the official portal, conversion to Markdown, and page assembly. The texts of the laws are not stored here; they come from the sources listed below.

## What the archive contains

- **3,235 laws published today:** 2,868 state acts (Constitution, ordinary and complementary laws, resolutions, amendments, and the Assembly's rules of procedure) and 367 municipal acts (366 from Rio Branco, 1 from Acrelândia).
- **Being updated:** collection from LEGIS, the state Chief of Staff's portal, covering 4,818 laws, 528 complementary laws, 1,527 decrees (regulatory decrees since May 2020), and 77 constitutional amendments, up to 2026.
- **Permanent URLs:** every law has its own page.
- **No search server:** search runs in the browser over a compressed index.

## Why it exists

The Legislative Assembly's system (SAPL) only has full text up to 2010. The official portal with consolidated texts is often slow and frequently does not respond to connections from outside the state. There was no place to search Acre's laws by their content, rather than only by number.

## Sources

| Source | What comes from it | License or terms |
|---|---|---|
| [ctresb/leis](https://github.com/ctresb/leis) | State archive up to 2009 and municipal acts | MIT |
| [LEGIS, Casa Civil do Acre](https://legis.ac.gov.br) | Consolidated text of laws, complementary laws, decrees, and amendments up to 2026 | Official public data |

## Building the site

Requires Python 3.10 or newer.

```bash
pip install -r requirements.txt

# 1. Base archive (clone ctresb/leis next to this folder)
git clone --depth 1 https://github.com/ctresb/leis ../leis

# 2. Collect from LEGIS (slow, about 2 s per act, resumable)
python3 coletar_legis.py legis-raw

# 3. Convert to Markdown with YAML front matter
python3 -I converter_legis.py legis-raw legis-md

# 4. Build the site into site/
python3 -I montar.py ../leis
```

To check the generated copy, run `python3 ops/smoke.py --dir site`.

`ops/atualizar.sh` runs the full cycle on a server:
1. Incremental collection.
2. Conversion and build into a new folder.
3. A list of what changed.
4. A smoke test of the new folder.
5. An atomic swap, which rolls back automatically if the test fails.

Paths are set through environment variables described at the top of the script. `nginx-leis.conf` is an example web server configuration.

## Data caveats

- **OCR text:** about 28% of the older state texts came from OCR and may contain recognition errors.
- **2007–2009 numbering:** the SAPL number sometimes differs from the printed number. For example, "nº 53" in the registry is Law 2,151. Search finds both forms.
- **Repealed text:** LEGIS marks repealed passages, and the converter handles them.
- **Not an official source:** this site is a research tool. For legal purposes, check the State Official Gazette (Diário Oficial do Estado).

## Contributing

Issues and pull requests are welcome, especially for:
- fixing OCR errors;
- adding other municipalities in Acre;
- adding ordinances and decrees from before 2020;
- adapting the generator to other Brazilian states.

The code, comments, and site are in Portuguese, since the audience is Brazilian.

## License

The code is released under the MIT License (see `LICENSE`). The texts of the laws are official acts and are not protected by copyright in Brazil (Law 9,610/1998, art. 8, IV). The ctresb/leis archive keeps its own license.
