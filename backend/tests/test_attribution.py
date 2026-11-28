"""批量认领署名测试：工作室交接按拟署名清单批量确认、档案认领、争议保留、
单件送展、重发保留原签名、逐件对账的完整业务流。

场景：三把藤扇中两把同名（扇-01、扇-02 同名「藤编团扇」），扇-03 为「藤编折扇」；
甲、乙对扇-02 的署名有冲突，同批扇-03 已确认由甲制作；接收方接受成组作者证明，
也允许已核实的单件独立送展。
"""
from __future__ import annotations

import uuid

import pytest

from app.services import attribution
from app.store import store


@pytest.fixture()
def batch_no():
    """每个用例使用独立批次号，结束后清理，避免共享内存仓库互相污染。"""
    no = f"BATCH-T-{uuid.uuid4().hex[:6].upper()}"
    yield no
    rows = store.rows("attribution_claim")
    rows[:] = [row for row in rows if row.get("批次号") != no]
    certs = store.rows("attribution_certificate")
    certs[:] = [cert for cert in certs if cert.get("批次号") != no]


def _create_fan_batch(batch_no: str) -> dict:
    """三把藤扇的交接批次：扇-01/扇-02 同名，拟署名均为甲。"""
    return attribution.create_batch(
        {"批次号": batch_no, "交接工作室": "藤编工作室", "负责人": "保护专员"},
        [
            {"登记编号": "扇-01", "拟署名": "甲"},
            {"登记编号": "扇-02", "拟署名": "甲"},
            {"登记编号": "扇-03", "拟署名": "甲"},
        ],
    )


def _item(batch: dict, reg_no: str) -> dict:
    return next(item for item in batch["items"] if item["登记编号"] == reg_no)


class TestBatchCreate:
    """创建认领批次：重名作品按登记编号区分。"""

    def test_create_with_duplicate_names(self, batch_no):
        result = _create_fan_batch(batch_no)
        assert result["ok"] is True
        assert "重名" in result["message"]
        batch = attribution.find_batch(batch_no)
        assert batch is not None
        assert batch["status"] == "草稿"
        assert batch["拟署名作品数"] == 3
        fan01, fan02 = _item(batch, "扇-01"), _item(batch, "扇-02")
        # 两把同名藤扇各自独立登记，不互相替换
        assert fan01["作品名称"] == fan02["作品名称"] == "藤编团扇"
        assert fan01["登记编号"] != fan02["登记编号"]
        assert fan01["作品ID"] != fan02["作品ID"]

    def test_create_rejects_unknown_reg_no(self, batch_no):
        result = attribution.create_batch(
            {"批次号": batch_no, "交接工作室": "藤编工作室"},
            [{"登记编号": "扇-99", "拟署名": "甲"}],
        )
        assert result["ok"] is False
        assert "扇-99" in result["message"]

    def test_create_rejects_duplicate_reg_no(self, batch_no):
        result = attribution.create_batch(
            {"批次号": batch_no, "交接工作室": "藤编工作室"},
            [{"登记编号": "扇-01", "拟署名": "甲"}, {"登记编号": "扇-01", "拟署名": "乙"}],
        )
        assert result["ok"] is False
        assert "重复" in result["message"]

    def test_create_rejects_duplicate_batch_no(self, batch_no):
        assert _create_fan_batch(batch_no)["ok"] is True
        again = _create_fan_batch(batch_no)
        assert again["ok"] is False
        assert "重发" in again["message"]


class TestConfirmAndArchiveClaim:
    """确认批次后确认单交传承人档案，甲、乙分别在个人档案认领。"""

    def test_confirm_delivers_slips(self, batch_no):
        _create_fan_batch(batch_no)
        result = attribution.confirm_batch(batch_no)
        assert result["ok"] is True
        batch = attribution.find_batch(batch_no)
        assert batch["status"] == "待认领"
        assert batch["发送次数"] == 1
        # 甲的档案收到 3 张确认单，乙的档案没有
        slips_jia = attribution.artisan_slips("甲")
        mine = [s for s in slips_jia["slips"] if s["批次号"] == batch_no]
        assert len(mine) == 3
        assert all(s["状态"] == "待认领" for s in mine)
        slips_yi = attribution.artisan_slips("乙")
        assert [s for s in slips_yi["slips"] if s["批次号"] == batch_no] == []

    def test_accept_issues_receipt(self, batch_no):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        result = attribution.respond_to_slip(batch_no, "扇-03", "甲", "接受")
        assert result["ok"] is True
        assert "确认回执" in result["message"]
        item = _item(attribution.find_batch(batch_no), "扇-03")
        assert item["状态"] == "已认领"
        assert item["认领人"] == "甲"
        assert item["签名时间"]
        assert item["回执号"].startswith(f"HZ-{batch_no}-扇-03")

    def test_respond_only_for_own_slip(self, batch_no):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        result = attribution.respond_to_slip(batch_no, "扇-01", "乙", "接受")
        assert result["ok"] is False
        assert "拟署名为 甲" in result["message"]

    def test_return_then_resend_redelivers(self, batch_no):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        returned = attribution.respond_to_slip(batch_no, "扇-01", "甲", "退回", "需核对底稿")
        assert returned["ok"] is True
        assert _item(attribution.find_batch(batch_no), "扇-01")["状态"] == "已退回"
        resent = attribution.resend_batch(batch_no)
        assert resent["ok"] is True
        assert "扇-01" in resent["重发"]
        assert _item(attribution.find_batch(batch_no), "扇-01")["状态"] == "待认领"


class TestDispute:
    """甲、乙对扇-02 署名冲突：进入争议，重名作品互不影响。"""

    def _setup(self, batch_no: str):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        for reg in ("扇-01", "扇-02", "扇-03"):
            attribution.respond_to_slip(batch_no, reg, "甲", "接受")

    def test_conflicting_claim_marks_dispute(self, batch_no):
        self._setup(batch_no)
        result = attribution.claim_work(batch_no, "扇-02", "乙", "扇-02 实为本人编制")
        assert result["ok"] is True
        assert "争议" in result["message"]
        batch = attribution.find_batch(batch_no)
        fan02 = _item(batch, "扇-02")
        assert fan02["状态"] == "争议中"
        assert fan02["争议"]["状态"] == "未解决"
        assert {p["认领人"] for p in fan02["争议"]["冲突方"]} == {"甲", "乙"}
        # 原认领痕迹保留在案
        assert fan02["认领人"] == "甲"
        assert fan02["签名时间"]
        assert batch["abnormal"] is True
        assert batch["争议件数"] == 1

    def test_duplicate_name_work_not_replaced(self, batch_no):
        self._setup(batch_no)
        before = _item(attribution.find_batch(batch_no), "扇-01").copy()
        attribution.claim_work(batch_no, "扇-02", "乙", "署名异议")
        after = _item(attribution.find_batch(batch_no), "扇-01")
        # 同名不同号：扇-02 的争议不影响扇-01 的署名与签名时间
        assert after["状态"] == "已认领"
        assert after["认领人"] == "甲"
        assert after["签名时间"] == before["签名时间"]
        assert after["回执号"] == before["回执号"]

    def test_disputed_work_cannot_get_certificate(self, batch_no):
        self._setup(batch_no)
        attribution.claim_work(batch_no, "扇-02", "乙", "署名异议")
        result = attribution.issue_single_certificate(batch_no, "扇-02")
        assert result["ok"] is False
        assert "争议" in result["message"]
        assert "不能取得可用于正式出具的作者证明" in result["message"]

    def test_unclaimed_work_cannot_get_certificate(self, batch_no):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        result = attribution.issue_single_certificate(batch_no, "扇-01")
        assert result["ok"] is False
        assert "尚未完成认领确认" in result["message"]


class TestCertificates:
    """送展证明：已核实单件可独立送展，成组证明不含争议件。"""

    def _setup_dispute(self, batch_no: str):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        for reg in ("扇-01", "扇-02", "扇-03"):
            attribution.respond_to_slip(batch_no, reg, "甲", "接受")
        attribution.claim_work(batch_no, "扇-02", "乙", "署名异议")

    def test_single_verified_work_exhibits_first(self, batch_no):
        self._setup_dispute(batch_no)
        result = attribution.issue_single_certificate(batch_no, "扇-03")
        assert result["ok"] is True
        assert "独立送展" in result["message"]
        cert = result["certificate"]
        assert cert["类型"] == "单件"
        assert cert["作品登记编号"] == ["扇-03"]
        assert cert["明细"][0]["作者"] == "甲"
        item = _item(attribution.find_batch(batch_no), "扇-03")
        assert item["证书号"] == cert["证书号"]

    def test_group_certificate_excludes_disputed(self, batch_no):
        self._setup_dispute(batch_no)
        result = attribution.issue_group_certificate(batch_no)
        assert result["ok"] is True
        cert = result["certificate"]
        assert cert["类型"] == "成组"
        assert sorted(cert["作品登记编号"]) == ["扇-01", "扇-03"]
        assert cert["未含作品"] == [
            {"登记编号": "扇-02", "作品名称": "藤编团扇", "原因": "署名争议未决"}
        ]

    def test_certificate_frozen_when_dispute_opens(self, batch_no):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        attribution.respond_to_slip(batch_no, "扇-02", "甲", "接受")
        issued = attribution.issue_single_certificate(batch_no, "扇-02")
        assert issued["ok"] is True
        attribution.claim_work(batch_no, "扇-02", "乙", "署名异议")
        cert = next(c for c in store.rows("attribution_certificate") if c["证书号"] == issued["certificate"]["证书号"])
        assert cert["状态"] == "冻结"


class TestResendAndReconcile:
    """重发原批次保留原认领与原签名，争议解决后逐件对账。"""

    def _setup_dispute(self, batch_no: str):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        for reg in ("扇-01", "扇-02", "扇-03"):
            attribution.respond_to_slip(batch_no, reg, "甲", "接受")
        attribution.claim_work(batch_no, "扇-02", "乙", "署名异议")

    def test_resend_preserves_claimant_and_sign_time(self, batch_no):
        self._setup_dispute(batch_no)
        batch = attribution.find_batch(batch_no)
        fan01_before = _item(batch, "扇-01").copy()
        fan03_before = _item(batch, "扇-03").copy()

        result = attribution.resend_batch(batch_no)
        assert result["ok"] is True
        assert sorted(result["保留"]) == ["扇-01", "扇-03"]
        assert result["争议保留"] == ["扇-02"]
        assert result["重发"] == []

        batch = attribution.find_batch(batch_no)
        assert batch["发送次数"] == 2
        fan01, fan03 = _item(batch, "扇-01"), _item(batch, "扇-03")
        assert fan01["认领人"] == fan01_before["认领人"] == "甲"
        assert fan01["签名时间"] == fan01_before["签名时间"]
        assert fan03["认领人"] == fan03_before["认领人"] == "甲"
        assert fan03["签名时间"] == fan03_before["签名时间"]
        # 未签的争议原样保留
        fan02 = _item(batch, "扇-02")
        assert fan02["状态"] == "争议中"
        assert fan02["争议"]["状态"] == "未解决"

    def test_repeat_claim_is_idempotent(self, batch_no):
        _create_fan_batch(batch_no)
        attribution.confirm_batch(batch_no)
        attribution.respond_to_slip(batch_no, "扇-03", "甲", "接受")
        before = _item(attribution.find_batch(batch_no), "扇-03").copy()
        again = attribution.claim_work(batch_no, "扇-03", "甲")
        assert again["ok"] is True
        after = _item(attribution.find_batch(batch_no), "扇-03")
        assert after["签名时间"] == before["签名时间"]
        assert after["回执号"] == before["回执号"]

    def test_resolve_resend_reconcile(self, batch_no):
        self._setup_dispute(batch_no)
        yi_claim_time = next(
            record["时间"]
            for record in _item(attribution.find_batch(batch_no), "扇-02")["认领记录"]
            if record["认领人"] == "乙"
        )
        # 争议解决：扇-02 裁定归乙
        resolved = attribution.resolve_dispute(batch_no, "扇-02", "乙", "底稿核对确认为乙编制")
        assert resolved["ok"] is True
        fan02 = _item(attribution.find_batch(batch_no), "扇-02")
        assert fan02["状态"] == "已认领"
        assert fan02["认领人"] == "乙"
        assert fan02["签名时间"] == yi_claim_time
        assert fan02["争议"]["状态"] == "已解决"

        # 重送原批号：全部保留原认领人与原签名时间
        snapshot = {
            item["登记编号"]: (item["认领人"], item["签名时间"])
            for item in attribution.find_batch(batch_no)["items"]
        }
        resent = attribution.resend_batch(batch_no)
        assert resent["ok"] is True
        assert sorted(resent["保留"]) == ["扇-01", "扇-02", "扇-03"]
        batch = attribution.find_batch(batch_no)
        assert batch["status"] == "已完成"
        assert batch["abnormal"] is False
        for item in batch["items"]:
            assert (item["认领人"], item["签名时间"]) == snapshot[item["登记编号"]]

        # 逐件对账
        report = attribution.reconcile_batch(batch_no)
        assert report["ok"] is True
        assert report["汇总"]["已认领"] == 3
        assert report["汇总"]["争议中"] == 0
        assert "对账齐" in report["对账结果"]
        lines = {line["登记编号"]: line for line in report["明细"]}
        assert lines["扇-01"]["认领人"] == "甲"
        assert lines["扇-01"]["署名变更"] == "否"
        assert lines["扇-02"]["认领人"] == "乙"
        assert lines["扇-02"]["署名变更"] == "是"
        assert lines["扇-02"]["争议"] == "已解决"
        assert lines["扇-03"]["认领人"] == "甲"

        # 裁定后扇-02 可以取得单件作者证明独立送展
        issued = attribution.issue_single_certificate(batch_no, "扇-02")
        assert issued["ok"] is True
        assert issued["certificate"]["明细"][0]["作者"] == "乙"

    def test_resolve_rejects_outsider(self, batch_no):
        self._setup_dispute(batch_no)
        result = attribution.resolve_dispute(batch_no, "扇-02", "传承人档案样例1", "无关裁定")
        assert result["ok"] is False
        assert "冲突方" in result["message"]


class TestFullHandoverScenario:
    """验收场景：创建一批认领 → 甲、乙各自档案认领 → 试办送展证明 →
    单件先送展、未签保留争议 → 争议解决 → 重送原批号 → 逐件对账。"""

    def test_handover_end_to_end(self, batch_no):
        # 1. 工作室交接：创建一批认领（三把藤扇，两把同名）
        created = _create_fan_batch(batch_no)
        assert created["ok"] is True
        assert "按登记编号区分" in created["message"]

        # 2. 确认批次，署名确认单交传承人档案
        assert attribution.confirm_batch(batch_no)["ok"] is True

        # 3. 甲在个人档案接受三件作品的署名确认单
        for reg in ("扇-01", "扇-02", "扇-03"):
            assert attribution.respond_to_slip(batch_no, reg, "甲", "接受")["ok"] is True
        # 同批扇-03 已确认由甲制作
        fan03 = _item(attribution.find_batch(batch_no), "扇-03")
        assert fan03["状态"] == "已认领" and fan03["认领人"] == "甲"

        # 4. 乙在个人档案对扇-02 登记认领，与甲冲突
        assert attribution.claim_work(batch_no, "扇-02", "乙", "扇-02 实为本人编制")["ok"] is True
        assert _item(attribution.find_batch(batch_no), "扇-02")["状态"] == "争议中"

        # 5. 试办送展证明：争议件不出证，已核实单件先送展
        assert attribution.issue_single_certificate(batch_no, "扇-02")["ok"] is False
        first = attribution.issue_single_certificate(batch_no, "扇-03")
        assert first["ok"] is True and first["certificate"]["状态"] == "有效"
        group = attribution.issue_group_certificate(batch_no)
        assert group["ok"] is True
        assert sorted(group["certificate"]["作品登记编号"]) == ["扇-01", "扇-03"]

        # 6. 未签时重发原批次：已确认保留原签名，争议原样保留
        fan03_sign = _item(attribution.find_batch(batch_no), "扇-03")["签名时间"]
        resent = attribution.resend_batch(batch_no)
        assert resent["争议保留"] == ["扇-02"]
        assert _item(attribution.find_batch(batch_no), "扇-03")["签名时间"] == fan03_sign
        assert _item(attribution.find_batch(batch_no), "扇-02")["争议"]["状态"] == "未解决"

        # 7. 争议解决后重送原批号并逐件对账
        assert attribution.resolve_dispute(batch_no, "扇-02", "乙", "底稿核对确认为乙编制")["ok"] is True
        assert attribution.resend_batch(batch_no)["ok"] is True
        report = attribution.reconcile_batch(batch_no)
        assert "对账齐" in report["对账结果"]
        lines = {line["登记编号"]: line for line in report["明细"]}
        assert (lines["扇-01"]["认领人"], lines["扇-02"]["认领人"], lines["扇-03"]["认领人"]) == ("甲", "乙", "甲")
        # 争议解决后扇-02 也可取得作者证明
        assert attribution.issue_single_certificate(batch_no, "扇-02")["ok"] is True
