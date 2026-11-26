import { api } from "../api/workbench.js";
import { errorText, field } from "../components/common/fields.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { table } from "../components/common/table.js";
import { submit } from "../hooks/submit.js";
import { el } from "../utils/dom.js";
import { time } from "../utils/format.js";

const example = {
  order_no: "GZ-2026-1124-01",
  signed_on: "2026-11-26",
  items: [
    { code: "YT-Q05", action: "revoke", dates: ["2026-11-24"] },
    { code: "YT-Q12", action: "restore", start_on: "2026-11-20", end_on: "2026-11-24" },
  ],
};

function actionText(action) {
  return action === "revoke" ? "撤销" : "恢复";
}

function itemSummary(order) {
  const items = order.items || [];
  return items.map(item => {
    const when = item.dates?.length
      ? item.dates.join("、")
      : item.start_on || item.end_on
        ? `${item.start_on || "最早"} 至 ${item.end_on || "以后"}`
        : "全部日期";
    return `${item.code} ${actionText(item.action)}（${when}）`;
  }).join("；") || "—";
}

function orderTable(orders) {
  return orders.length
    ? table(["更正单号", "签署日", "更正事项", "登记人", "入库时间", "指纹"], orders.map(order => [
      el("strong", {"data-testid": "correction-order-no"}, order.order_no),
      order.signed_on,
      itemSummary(order),
      order.actor,
      time(order.created_at),
      el("code", {}, (order.content_hash || "").slice(0, 10)),
    ]), "更正单目录")
    : empty("暂无更正单。发证方补单后，由资料操作员整单登记。");
}

function structuredForm(onSaved) {
  const form = el("form", {id: "correction-form", class: "correction-form"},
    el("div", {class: "form-grid"},
      field("更正单号", el("input", {name: "order_no", required: true, maxlength: 120, placeholder: "GZ-2026-1124-01"})),
      field("证书编号", el("input", {name: "code", required: true, placeholder: "YT-Q05"})),
      field("签署日期", el("input", {name: "signed_on", type: "date", required: true})),
      field("追溯开始日", el("input", {name: "effective_on", type: "date", required: true}), "撤销/恢复从该巡检日起适用；如需限定区间可再填截止日。"),
      field("追溯截止日（可选）", el("input", {name: "effective_to", type: "date"})),
      field("更正效力", el("select", {name: "action"},
        el("option", {value: "revoke"}, "撤销效力"),
        el("option", {value: "restore"}, "恢复效力")))),
    errorText(),
    el("div", {class: "form-actions"},
      el("button", {type: "submit"}, "登记更正单（补单）"),
      el("span", {"data-testid": "correction-save-status", role: "status"})));
  submit(form, async values => {
    const payload = {
      order_no: values.get("order_no"),
      code: values.get("code"),
      signed_on: values.get("signed_on"),
      action: values.get("action"),
    };
    if (values.get("effective_on")) payload.effective_on = values.get("effective_on");
    if (values.get("effective_to")) payload.effective_to = values.get("effective_to");
    const saved = await api.createCorrection(payload);
    form.querySelector("[data-testid=correction-save-status]").textContent = saved.deduplicated
      ? "相同单号和内容已登记，未重复登记。"
      : "更正单已整单入库，新批次可立即采用。";
    form.reset();
    await onSaved();
  });
  return form;
}

function jsonForm(onSaved) {
  const form = el("form", {id: "correction-json-form"},
    field("高级：整单 JSON（可含多条事项、日期列表或区间）",
      el("textarea", {name: "payload", rows: 12, spellcheck: "false"}, JSON.stringify(example, null, 2))),
    errorText(),
    el("div", {class: "form-actions"},
      el("button", {type: "submit"}, "按 JSON 登记更正单/补单"),
      el("span", {"data-testid": "correction-json-status", role: "status"})));
  submit(form, async values => {
    let payload;
    try {
      payload = JSON.parse(values.get("payload"));
    } catch {
      throw new Error("更正单 JSON 无法解析，请检查括号、引号和逗号");
    }
    const saved = await api.createCorrection(payload);
    form.querySelector("[data-testid=correction-json-status]").textContent = saved.deduplicated
      ? "重试已识别：未重复登记。"
      : "登记成功。";
    await onSaved();
  });
  return form;
}

export async function correctionsPage(config, user) {
  let orders = await api.corrections();
  const host = el("div", {"data-testid": "correction-list"}, orderTable(orders));
  async function refresh() {
    orders = await api.corrections();
    host.replaceChildren(orderTable(orders));
  }
  const canRegister = user.role === "operator";
  return el("div", {class: "page corrections"},
    pageHeading("更正单/补单与追溯材料", "发证方补单可追溯撤销或恢复效力；晚签优先、早签补空，重试同单不重复，同号异文会退回。"),
    section("更正单目录", host),
    canRegister
      ? el("div", {class: "split"},
        section("快速登记", structuredForm(refresh)),
        section("多事项整单", jsonForm(refresh)))
      : section("登记权限", empty("当前账号可查看更正单；资料操作员可登记。")));
}
