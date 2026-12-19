"""主計總處國民所得統計 XML。只接受精確項目名、年頻率、原始值。"""

from __future__ import annotations

from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree, common

from ..contracts import Cell, Config, FileSpec, ParsedSource, SourceConfig, SourceParseError, parse_number
from ._files import fingerprint, reject_html

PARSER_VERSION = "dgbas-1"
FIELDS = ("Item", "TIME_PERIOD", "FREQ", "TYPE", "Item_VALUE")
ECONOMY = "TWN"


def parse_file(path: Path, file: FileSpec, spec: SourceConfig, config: Config, into: ParsedSource) -> None:
    name = path.name
    reject_html(path)
    try:
        root = ElementTree.parse(path).getroot()
    except (ParseError, common.DefusedXmlException) as error:
        raise SourceParseError(f"XML 無法解析：{error}", file=name) from error
    datasets = [root] if root.tag == "DataSet" else root.findall(".//DataSet")
    observations = [obs for dataset in datasets for obs in dataset.findall("Obs")]
    if not observations:
        raise SourceParseError("找不到 DataSet/Obs", file=name)

    wanted = {s.raw_key: metric for metric, s in spec.metrics.items()}
    found: set[str] = set()
    items: set[tuple[str, str, str]] = set()
    years: set[int] = set()
    for index, obs in enumerate(observations, start=1):
        where = f"Obs[{index}]"
        record = {}
        for tag in FIELDS:
            node = obs.find(tag)
            if node is None:
                raise SourceParseError(f"缺元素 {tag}", file=name, locator=where)
            record[tag] = (node.text or "").strip()
        items.add((record["Item"], record["FREQ"], record["TYPE"]))
        if record["FREQ"] != "Y" or record["TYPE"] != "原始值" or record["Item"] not in wanted:
            continue
        if not record["TIME_PERIOD"].isdigit() or len(record["TIME_PERIOD"]) != 4:
            raise SourceParseError(f"年份不是西元四位數：{record['TIME_PERIOD']!r}", file=name, locator=where)
        found.add(record["Item"])
        year = int(record["TIME_PERIOD"])
        years.add(year)
        if year not in config.years.with_warmup:
            continue
        value = parse_number(record["Item_VALUE"], file=name, locator=where)
        metric = wanted[record["Item"]]
        if ECONOMY in config.economies:
            into.labels.setdefault(ECONOMY, "中華民國（臺灣）統計，原檔未列經濟體欄")
            into.add(Cell(metric, ECONOMY, year, value, record["Item_VALUE"], record["Item"], name, where))
    lost = sorted(set(wanted) - found)
    if lost:
        raise SourceParseError(f"找不到指定項目 {lost}，不以相似名稱替代", file=name)

    into.release = f"國民所得統計-常用資料-年（{min(years)}–{max(years)}）"
    into.vintage = into.release
    into.updated_at[name] = ""
    into.fingerprints[name] = fingerprint(sorted(items))
    into.facts["real_gdp_growth_pct"] = {"items_in_file": len({i for i, _, _ in items})}
