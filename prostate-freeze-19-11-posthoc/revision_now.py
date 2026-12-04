"""revision_now.py — текущая ревизия баз без перезаписи цитируемого среза 15.11.

Прибор штатный (`scripts/ревизия_баз_15_11.py`), переопределены только пути записи:
артефакт и документ 15.11 процитированы хэшами, подменять их нельзя. Сети нет,
вызовов модели нет, расход 0,00 USD.
"""
import importlib.util
import json
import sys
from pathlib import Path

КОРЕНЬ = Path("C:/Users/Admin/AppData/Local/Temp/qoder-102-scratch/wt-chembl")
ПУТЬ_ПРИБОРА = КОРЕНЬ / "scripts" / "ревизия_баз_15_11.py"
АРТЕФАКТ = КОРЕНЬ / "docs" / "замеры" / "ревизия_баз_19_11.json"
ДОКУМЕНТ = КОРЕНЬ / "docs" / "РЕВИЗИЯ_БАЗ_19_11.md"
ПРЕЖНИЙ = КОРЕНЬ / "docs" / "замеры" / "ревизия_баз_15_11.json"

сп = importlib.util.spec_from_file_location("ревизия_баз", ПУТЬ_ПРИБОРА)
прибор = importlib.util.module_from_spec(сп)
сп.loader.exec_module(прибор)
прибор.АРТЕФАКТ = АРТЕФАКТ
прибор.ДОКУМЕНТ = ДОКУМЕНТ

до = (json.loads(ПРЕЖНИЙ.read_text(encoding="utf-8"))["ревизия"]["сводка"]
      if ПРЕЖНИЙ.exists() else {})

sys.argv = [ПУТЬ_ПРИБОРА.name]
код = прибор.main()

if до:
    после = json.loads(АРТЕФАКТ.read_text(encoding="utf-8"))["ревизия"]["сводка"]
    print("\n=== сводка счётчиков: срез 15.11 → сейчас ===")
    for имя in sorted(set(до) | set(после)):
        флаг = "" if до.get(имя) == после.get(имя) else "   ← ИЗМЕНИЛОСЬ"
        print(f"  {имя}: {до.get(имя)} → {после.get(имя)}{флаг}")
print(f"РЕВИЗИЯ_КОД={код}")
sys.exit(код)
