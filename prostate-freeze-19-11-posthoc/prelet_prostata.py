"""prelet_prostata.py — пролёт продуктового контура на простатическом входе, до заморозки корпуса.

Зачем. Владелец 19.11 требует до заморозки корпуса убедиться, что «всё работает старым
способом» и ничего не утеряно. Это не тест отдельной базы, а тест цепочки, которой сделаны пять
болезней: идентичность → механизм → новизна → испытания → вторая и третья волны.

Никаких научных утверждений здесь не формулируется: `claim` не передаётся, и секция
свидетельств честно встаёт в NOT_RUN. Утверждения появятся только в замороженном корпусе.

Коды болезни берутся не из памяти, а из штатной карты имён `open_targets_карта`.
Вызовов модели ноль, расход 0,00 USD.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path("C:/Users/Admin/AppData/Local/Temp/qoder-102-scratch/wt-chembl")
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from helix_pipeline.engine import базы_второй_волны as в2  # noqa: E402
from helix_pipeline.engine import оркестратор_досье as од  # noqa: E402

ИМЕНА_БОЛЕЗНЕЙ = ["prostate cancer", "prostatic neoplasms", "breast cancer"]
карта = в2.open_targets_карта(ИМЕНА_БОЛЕЗНЕЙ)
print("=== карта имён → коды (Open Targets) ===")
print(json.dumps(карта, ensure_ascii=False)[:900], flush=True)

вход = {"candidate": "enzalutamide", "disease": "prostatic neoplasms", "gene": "AR",
        "bases_wave2": True, "bases_wave3": True}
начало = time.monotonic()
тело = од.собрать_по_цепочке(вход, получить=од.получить_http)
секунд = round(time.monotonic() - начало, 2)

секции = тело.get("sections") or {}
идент = секции.get("identity") or {}
нов = секции.get("novelty") or {}
три = секции.get("trials") or {}
мех = секции.get("mechanism") or {}
базы_новизны = {р.get("база"): (р.get("статус"), р.get("найдено"))
                for р in (нов.get("receipts") or []) if isinstance(р, dict)}

print(f"\n=== пролёт досье: {секунд} с, расход_usd={тело.get('cost_usd')} ===")
print(f"статус продукта: {тело.get('status')}")
print(f"идентичность: state={идент.get('state')} имя={идент.get('name')!r} "
      f"chembl={идент.get('molecule_chembl_id')} max_phase={идент.get('max_phase')}")
print(f"болезнь разрешена через MeSH: {идент.get('disease_resolved')} "
      f"(статус {(идент.get('disease_resolution') or {}).get('статус')})")
print(f"механизм: state={мех.get('state')} мишеней={len(мех.get('mechanisms') or [])}")
print(f"новизна: state={нов.get('state')} базы={json.dumps(базы_новизны, ensure_ascii=False)}")
print(f"испытания: state={три.get('state')} на_странице={три.get('raw_count')} "
      f"спонсоров={три.get('independent_sponsors')} оборванных={len(три.get('stopped_for_clinical_reason') or [])}")
for слой in ("bases_wave2", "bases_wave3"):
    дан = тело.get(слой) or {}
    базы = дан.get("bases") if isinstance(дан.get("bases"), dict) else дан
    print(f"{слой}: state={дан.get('state')} "
          f"{json.dumps({k: (v or {}).get('state') for k, v in базы.items() if isinstance(v, dict)}, ensure_ascii=False)}")
print(f"флаги: {тело.get('flags')}")
print(f"отпечаток квитанции: {(тело.get('receipt_sha256') or '')[:16]}")

(OUT / "12_ПРОЛЁТ_ПРОСТАТА.json").write_text(
    json.dumps({"сделано_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ"), "вход": вход,
                "секунд": секунд, "карта_кодов_болезни": карта,
                "статус": тело.get("status"), "флаги": тело.get("flags"),
                "отпечаток_квитанции": тело.get("receipt_sha256"),
                "расход_usd": тело.get("cost_usd"), "вызовов_модели": 0,
                "тело": тело}, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8", newline="\n")
print("файл: 12_ПРОЛЁТ_ПРОСТАТА.json")
