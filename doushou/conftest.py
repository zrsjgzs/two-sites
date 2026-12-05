# -*- coding: utf-8 -*-
"""pytest mark 注册（附录C补遗四：证据等级标注，2026-10-24 用户裁定）。

等级定义（docs/plan.md 附录 C 补遗四）：
  S = 影印件对读；A = 两个独立权威电子底本互校一致；B = 现代印刷著作单源。
  non-oracle = 回归快照：非典籍答案，仅防行为漂移。

用法：@pytest.mark.oracle_B 等；等级变更须在 docs/liuren_refs.md §六 留痕
（原等级 → 新等级 → 依据）。
"""


def pytest_configure(config):
    for mark, desc in [
        ("oracle_S", "S级 oracle：影印件对读"),
        ("oracle_A", "A级 oracle：两个独立权威电子底本互校一致"),
        ("oracle_B", "B级 oracle：现代印刷著作单源"),
        ("non-oracle", "回归快照：非典籍答案，仅防行为漂移"),
        ("variant", "存在书内变读/异文：期望值只采正文读法，等级封顶 B"),
    ]:
        config.addinivalue_line("markers", f"{mark}: {desc}")
