"""Автор и «кем сохранён» в отчёте после сохранения в Word: учётная запись Word Н.А. Митькина.

Word при сохранении пишет в docProps/core.xml своё имя пользователя для «кем сохранён»; здесь оба поля
приводятся к одной записи, остальное содержимое файла не меняется.

    python scripts/report/fix_core_props.py <отчёт.docx> ["Nikita Mitkin"]
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path


def main(path: Path, name: str) -> None:
    fd, name_tmp = tempfile.mkstemp(suffix=".docx")
    os.close(fd)  # Windows keeps an open descriptor locked
    tmp = Path(name_tmp)
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "docProps/core.xml":
                x = data.decode("utf-8")
                x = re.sub(r"<dc:creator>.*?</dc:creator>", f"<dc:creator>{name}</dc:creator>", x)
                x = re.sub(r"<cp:lastModifiedBy>.*?</cp:lastModifiedBy>",
                           f"<cp:lastModifiedBy>{name}</cp:lastModifiedBy>", x)
                data = x.encode("utf-8")
            zout.writestr(item, data)
    shutil.move(tmp, path)
    print("author and last saved by:", name)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "Nikita Mitkin")
