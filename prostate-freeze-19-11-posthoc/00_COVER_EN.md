# Prostate dossier — the frozen construction you asked for, delivered POST-HOC

This folder answers your request in comment `7000092141` (19 November): "Send me the frozen
digest of the prostate dossier before any results exist." It is the construction, not the results.

## Status, stated against ourselves

- The corpus and its instruments were frozen on **19 November 2026**. The digest document
  (`17_ДАЙДЖЕСТ_ДО_РЕЗУЛЬТАТОВ_ПРОСТАТА_19_11.md`) was written that day and **never sent to you**.
- On **2 December 2026** we ran the prostate dossier and produced results. The pre-commitment
  interval you asked for was therefore broken **by us**. Sending the digest now does not repair
  it, and we do not ask you to treat this as a pre-commitment. It is labelled **post-hoc**.
- The frozen digest file is **not rewritten**. The dated correction
  (`28_ПОПРАВКА_К_ДАЙДЖЕСТУ_19_11.md`) travels beside it, exactly as it was written on 19 November.

## What the correction says, in short

Relative to the commit named in the digest (`80f4c78`), five product files carried **uncommitted**
edits at the time of the run. The corpus itself did not change: 397,593 bytes, SHA-256
`dc921c8b7efc6d07c602be16f9035f71923a0cb734eaba1ce6da4672a6f496ae`, and the runner refuses to
start if that hash does not match. The direction of the code change is **against us**: the novelty
fix lowers the counters (PubMed 15,164 -> 4,011; OpenAlex 235,231 -> 29,159 on the control input),
because gene synonyms had been leaking into the substance query. No model was called; cost $0.00.

## How to verify

`sha256sum -c 16_ХЭШИ_ДАЙДЖЕСТА_ПРОСТАТА.txt` inside this folder checks the eleven pinned files.
Two caveats so the check does not manufacture a false alarm:

1. The inventory also lists three AK-MASTER files (canon, passport, module registry). They are
   **already in this repository** at `ak-master-dossier/` (commit `929b49a`, sent 16 November) with
   identical digests; they are not duplicated here.
2. The last inventory line (`0c2c5a63…`) is a **derived** hash of the corpus content with the
   timestamp field removed, not a file on disk. It is not checkable by `sha256sum -c`.

## What is NOT in this folder

- The dossier **results** of 2 December. Our owner restricts prostate results from release; they
  are not published here and are not attached to this letter.
- Any key, token or credential. The probe scripts read environment variables; no values are present.
- Our closed sensor code and our own sensor-defect report.

## The way forward we propose

Freeze a **new** corpus, send you its digest **before any run**, then run it end to end and send
the raw output including whatever reads badly for us. You audit the construction, not the results,
and publish whatever you find — including if you find nothing. The 2 December results stay labelled
as taken without a pre-commitment.

## Language

The documents are the Russian originals, unchanged, because they are the frozen artefacts.
This cover is the English map. If you want a full English translation of the digest and the
correction, say so and we will send it as a separate dated file, leaving the originals intact.

## Contents

| file | bytes | SHA-256 |
|---|---|---|
| `10_РЕЗОЛВЕР_БОЛЕЗНИ.json` | 3,424 | `def5d83d68ef2b19e07be007a870133a6d528ba2f71a8ddfaf3130b252dc735c` |
| `11_ЗОНД_ВСЕХ_БАЗ.json` | 563 | `3f7b4249194ae176759f5d1bb828327c6965a55cf475d6be9e089404ed3ca185` |
| `12_ПРОЛЁТ_ПРОСТАТА.json` | 35,036 | `2eb53c490ad27aa410b1a59925efbc606d41dd076ec1a40c397ee5f600fb002f` |
| `13_ПРОВЕРКА_СЧЁТЧИКОВ_И_БАЗ_19_11.md` | 9,319 | `3dcafa70081434950da333e3183f60086cba9b3e8fee6529874c1080b69802e4` |
| `14_КОРПУС_ПРОСТАТА.json` | 397,593 | `dc921c8b7efc6d07c602be16f9035f71923a0cb734eaba1ce6da4672a6f496ae` |
| `16_ХЭШИ_ДАЙДЖЕСТА_ПРОСТАТА.txt` | 1,768 | `e0f46ac9791f8d207782cb8355faaf1ee69243bbd5bafe0aff6f179f98d949ff` |
| `17_ДАЙДЖЕСТ_ДО_РЕЗУЛЬТАТОВ_ПРОСТАТА_19_11.md` | 9,305 | `b742ee0c1d12634a0cd70eab27010364632c06b0e9c92e6307610f20c490b411` |
| `28_ПОПРАВКА_К_ДАЙДЖЕСТУ_19_11.md` | 5,140 | `a80cce86446f30da62dd9ef2d1424f6218e539942bc54cad2a4c4fbd18755fa4` |
| `corpus_prostate_19_11.py` | 15,450 | `3d8edd525497314f455c325c80955d9bfb12e7e444c005ff82a04323de8a380f` |
| `diff_sections_19_11.py` | 4,307 | `eab2a8c19dbf06f754cbd70881e07f5fdf035c009320afcd9489dfacf901e9a4` |
| `mesh_terms_19_11.py` | 4,628 | `08f2edb2fff204b0f53d61b9a3d692ba7f14835b9b43374d7f26c1bee81759be` |
| `prelet_prostata.py` | 4,818 | `47046fbf197754e7b5afa10685106224a0d1ab28e20f4b1b5084d3ddb324c230` |
| `probe_all_sources_19_11.py` | 3,617 | `7496ef978a1e3a3a67076eb2c5e129b16c014ea4e09711b0b3bbff82ab1ebb48` |
| `revision_now.py` | 1,983 | `df3447e3f3f78c8587d9d6f73601cf29d38a40cb964a4fa3b7a4d81530a1c2a0` |
