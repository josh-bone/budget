// frontend/app.ts
var money = (value) => value.toLocaleString(void 0, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
function drawPie(canvas, categories) {
  const context = canvas.getContext("2d");
  if (!context) return;
  const bounds = canvas.getBoundingClientRect();
  const size = Math.min(bounds.width, bounds.height);
  const scale = window.devicePixelRatio || 1;
  canvas.width = size * scale;
  canvas.height = size * scale;
  context.setTransform(scale, 0, 0, scale, 0, 0);
  context.clearRect(0, 0, size, size);
  const total = categories.reduce((sum, item) => sum + item.amount, 0);
  let angle = -Math.PI / 2;
  for (const item of categories) {
    const next = angle + (total ? item.amount / total : 0) * Math.PI * 2;
    context.beginPath();
    context.moveTo(size / 2, size / 2);
    context.arc(size / 2, size / 2, size / 2, angle, next);
    context.closePath();
    context.fillStyle = item.color;
    context.fill();
    angle = next;
  }
  if (!categories.length) {
    context.beginPath();
    context.arc(size / 2, size / 2, size / 2, 0, Math.PI * 2);
    context.fillStyle = "#e5e7eb";
    context.fill();
  }
  let tooltip = canvas.parentElement?.querySelector(".pie-tooltip");
  if (!tooltip && canvas.parentElement) {
    tooltip = document.createElement("div");
    tooltip.className = "pie-tooltip";
    tooltip.setAttribute("role", "tooltip");
    tooltip.hidden = true;
    canvas.parentElement.append(tooltip);
  }
  canvas.onmousemove = (event) => {
    if (!tooltip || !categories.length || !total) return;
    const rect = canvas.getBoundingClientRect();
    const x = event.clientX - rect.left - rect.width / 2;
    const y = event.clientY - rect.top - rect.height / 2;
    if (Math.hypot(x, y) > size / 2) {
      tooltip.hidden = true;
      return;
    }
    let pointerAngle = Math.atan2(y, x) + Math.PI / 2;
    if (pointerAngle < 0) pointerAngle += Math.PI * 2;
    let sliceEnd = 0;
    const category = categories.find((item) => {
      sliceEnd += item.amount / total * Math.PI * 2;
      return pointerAngle < sliceEnd;
    });
    if (!category) return;
    tooltip.textContent = category.name;
    tooltip.hidden = false;
    tooltip.style.left = `${event.clientX + 12}px`;
    tooltip.style.top = `${event.clientY + 12}px`;
  };
  canvas.onmouseleave = () => {
    if (tooltip) tooltip.hidden = true;
  };
}
async function refreshSpend(section) {
  const form = document.querySelector("form.filters");
  const canvas = section.querySelector("canvas");
  if (!form || !canvas) return;
  const url = new URL(section.dataset.spendUrl ?? "", window.location.href);
  const params = new URLSearchParams();
  new FormData(form).forEach((value, key) => {
    if (typeof value === "string") params.append(key, value);
  });
  const leafView = document.querySelector('form.filters input[name="leaf"]');
  params.set("leaf", leafView?.checked ? "1" : "0");
  url.search = params.toString();
  const response = await fetch(url);
  if (!response.ok) throw new Error("Could not refresh spending chart");
  const data = await response.json();
  drawPie(canvas, data.breakdown);
  section.querySelector(".spend-total").textContent = `Total spend: $${money(data.total)}`;
  const legend = section.querySelector(".legend");
  const empty = section.querySelector(".muted");
  if (data.breakdown.length) {
    const list = legend ?? document.createElement("ul");
    list.className = "legend";
    list.replaceChildren(
      ...data.breakdown.map((item) => {
        const entry = document.createElement("li");
        const swatch = document.createElement("span");
        swatch.className = "swatch";
        swatch.style.backgroundColor = item.color;
        const label = document.createElement("span");
        label.textContent = `${item.name}: $${money(item.amount)} (${item.percent.toFixed(1)}%)`;
        entry.append(swatch, label);
        return entry;
      })
    );
    if (!legend) empty?.replaceWith(list);
  } else if (!empty) {
    const message = document.createElement("p");
    message.className = "muted";
    message.textContent = "No spending found for this period.";
    legend?.replaceWith(message);
  }
}
function initCategoryDropdown() {
  const dropdown = document.getElementById("catDropdown");
  const summary = document.getElementById("catSummary");
  const selectAll = document.getElementById("catSelectAll");
  if (!dropdown || !summary || !selectAll) return;
  const checkboxes = Array.from(dropdown.querySelectorAll(".cat-cb"));
  const sync = () => {
    const checked = checkboxes.filter((checkbox) => checkbox.checked);
    summary.textContent = checked.length === 0 ? "All categories" : checked.length === checkboxes.length ? `All (${checked.length})` : checked.length === 1 ? checked[0].parentElement.textContent.trim() : `${checked.length} selected`;
    selectAll.checked = checkboxes.length > 0 && checked.length === checkboxes.length;
    selectAll.indeterminate = checked.length > 0 && checked.length < checkboxes.length;
  };
  selectAll.addEventListener("change", () => {
    checkboxes.forEach((checkbox) => {
      checkbox.checked = selectAll.checked;
    });
    sync();
  });
  checkboxes.forEach((checkbox) => checkbox.addEventListener("change", sync));
  document.addEventListener("click", (event) => {
    if (!dropdown.contains(event.target)) dropdown.removeAttribute("open");
  });
  sync();
}
function initDateFilters() {
  const form = document.querySelector("form.filters");
  const month = form?.querySelector('select[name="month"]');
  const start = form?.querySelector('input[name="start_date"]');
  const end = form?.querySelector('input[name="end_date"]');
  if (!month || !start || !end) return;
  month.addEventListener("change", () => {
    if (month.value) {
      start.value = "";
      end.value = "";
    }
  });
  const clearMonth = () => {
    if (start.value || end.value) month.value = "";
  };
  start.addEventListener("change", clearMonth);
  end.addEventListener("change", clearMonth);
}
function initCategoryEditing() {
  document.querySelectorAll(".category-form, .reset-form").forEach((form) => {
    form.querySelector('select[name="category_id"]')?.addEventListener("change", () => form.requestSubmit());
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const row = form.closest("tr");
      if (!row) return;
      const select = form.querySelector('select[name="category_id"]');
      const submittedValue = select?.value ?? "";
      try {
        const response = await fetch(form.action, {
          method: "POST",
          headers: { "X-Requested-With": "fetch" },
          body: new FormData(form)
        });
        const result = await response.json();
        if (!response.ok || "error" in result)
          throw new Error("error" in result ? result.error : "Update failed");
        row.querySelector(".manual")?.remove();
        if (result.manual) {
          const badge = document.createElement("span");
          badge.className = "manual";
          badge.title = "Manually categorized";
          badge.textContent = "Manual";
          row.querySelector(".category-form")?.append(" ", badge);
        }
        const reset = row.querySelector(".reset-form");
        if (reset) reset.style.display = result.manual ? "inline" : "none";
        const activeCategory = new URLSearchParams(window.location.search).get("category_id");
        if (activeCategory && (activeCategory === "uncategorized" ? result.category_id !== null : String(result.category_id) !== activeCategory))
          row.remove();
        if (!document.querySelector("tbody tr")) {
          const body = document.querySelector("tbody");
          if (body)
            body.innerHTML = '<tr><td colspan="6">No transactions match these filters.</td></tr>';
        }
        const count = document.querySelector("body > p.muted");
        if (count && row.isConnected === false) {
          const current = Number(count.textContent?.match(/\d+/)?.[0] ?? 0);
          count.textContent = `${Math.max(0, current - 1)} transaction${current === 2 ? "" : "s"}`;
        }
        const spend = document.querySelector(".spend");
        if (spend) await refreshSpend(spend);
      } catch (error) {
        if (select) select.value = submittedValue;
        window.alert(error instanceof Error ? error.message : "Could not update category.");
      }
    });
  });
}
function initTrend() {
  const canvas = document.getElementById("net-worth-chart");
  const url = canvas?.dataset.trendUrl;
  if (!canvas || !url) return;
  fetch(url).then((response) => response.json()).then((data) => {
    const context = canvas.getContext("2d");
    if (!context || !data.length) return;
    const draw = () => {
      const bounds = canvas.getBoundingClientRect();
      const scale = window.devicePixelRatio || 1;
      canvas.width = bounds.width * scale;
      canvas.height = bounds.height * scale;
      context.setTransform(scale, 0, 0, scale, 0, 0);
      const width = bounds.width, height = bounds.height, pad = { left: 60, right: 12, top: 14, bottom: 34 };
      const values = data.map((point) => point.amount);
      const min = Math.min(...values), max = Math.max(...values), span = max - min || Math.max(Math.abs(max) * 0.1, 1);
      const x = (index) => pad.left + (data.length === 1 ? (width - pad.left - pad.right) / 2 : index * (width - pad.left - pad.right) / (data.length - 1));
      const y = (value) => pad.top + (max - value + span * 0.08) * (height - pad.top - pad.bottom) / (span * 1.16);
      context.clearRect(0, 0, width, height);
      context.font = "10px DM Mono, monospace";
      context.fillStyle = "#6b6760";
      context.strokeStyle = "#d4cfc6";
      for (let index = 0; index < 4; index++) {
        const value = min + span * index / 3, yy = y(value);
        context.beginPath();
        context.moveTo(pad.left, yy);
        context.lineTo(width - pad.right, yy);
        context.stroke();
        context.textAlign = "right";
        context.fillText(`$${Math.round(value).toLocaleString()}`, pad.left - 8, yy + 3);
      }
      context.beginPath();
      data.forEach(
        (point, index) => index ? context.lineTo(x(index), y(point.amount)) : context.moveTo(x(index), y(point.amount))
      );
      context.strokeStyle = "#2c5f8a";
      context.lineWidth = 2;
      context.stroke();
      data.forEach((point, index) => {
        context.beginPath();
        context.arc(x(index), y(point.amount), 3, 0, Math.PI * 2);
        context.fillStyle = "#2c5f8a";
        context.fill();
        if (index === 0 || index === data.length - 1 || data.length < 7) {
          context.fillStyle = "#6b6760";
          context.textAlign = index === 0 ? "left" : index === data.length - 1 ? "right" : "center";
          context.fillText(point.date, x(index), height - 10);
        }
      });
    };
    draw();
    window.addEventListener("resize", draw);
  });
}
function initTransactionSplitting() {
  const modal = document.getElementById("splitModal");
  const rowsContainer = document.getElementById("splitRows");
  const template = document.getElementById("splitCategoryOptions");
  const txMeta = document.getElementById("splitTxMeta");
  const allocatedEl = document.getElementById("splitAllocated");
  const remainingEl = document.getElementById("splitRemaining");
  const errorEl = document.getElementById("splitError");
  const addBtn = document.getElementById("splitAddBtn");
  const saveBtn = document.getElementById("splitSaveBtn");
  const cancelBtn = document.getElementById("splitCancelBtn");
  const closeBtn = document.getElementById("splitCloseBtn");
  const unsplitBtn = document.getElementById("splitUnsplitBtn");
  if (!modal || !rowsContainer || !template || !txMeta || !allocatedEl || !remainingEl || !errorEl || !addBtn || !saveBtn || !cancelBtn || !closeBtn || !unsplitBtn) {
    return;
  }
  let currentAccountId = "";
  let currentTxId = "";
  let targetMagnitude = 0;
  let txSign = -1;
  const formatMoney = (val) => `$${val.toFixed(2)}`;
  const showError = (msg) => {
    if (!msg) {
      errorEl.hidden = true;
      errorEl.textContent = "";
    } else {
      errorEl.hidden = false;
      errorEl.textContent = msg;
    }
  };
  const getRowInputs = () => Array.from(rowsContainer.querySelectorAll(".split-row")).map((rowEl) => ({
    rowEl,
    select: rowEl.querySelector("select"),
    amountInput: rowEl.querySelector('input[type="number"]'),
    noteInput: rowEl.querySelector('input[type="text"]'),
    removeBtn: rowEl.querySelector(".split-remove-btn")
  }));
  const updateTotals = () => {
    const inputs = getRowInputs();
    let allocated = 0;
    let hasZeroOrInvalid = false;
    for (const { amountInput } of inputs) {
      const val = Number.parseFloat(amountInput.value);
      if (!Number.isFinite(val) || Math.abs(val) < 5e-3) {
        hasZeroOrInvalid = true;
      } else {
        allocated += val;
      }
    }
    const remaining = Math.round((targetMagnitude - allocated) * 100) / 100;
    allocatedEl.textContent = formatMoney(allocated);
    remainingEl.textContent = formatMoney(remaining);
    const isExact = Math.abs(remaining) < 5e-3;
    const validCount = inputs.length >= 2;
    saveBtn.disabled = !validCount || !isExact || hasZeroOrInvalid;
    inputs.forEach(({ removeBtn }) => {
      removeBtn.disabled = inputs.length <= 2;
    });
  };
  const addSplitRow = (categoryId, amountVal, note) => {
    const rowEl = document.createElement("div");
    rowEl.className = "split-row";
    const select = document.createElement("select");
    select.setAttribute("aria-label", "Split category");
    select.appendChild(template.content.cloneNode(true));
    select.value = categoryId !== null ? String(categoryId) : "";
    const amountInput = document.createElement("input");
    amountInput.type = "number";
    amountInput.step = "0.01";
    amountInput.placeholder = "0.00";
    amountInput.setAttribute("aria-label", "Split amount");
    amountInput.value = amountVal;
    amountInput.dataset.auto = amountVal === "" ? "1" : "0";
    const noteInput = document.createElement("input");
    noteInput.type = "text";
    noteInput.placeholder = "Optional note";
    noteInput.setAttribute("aria-label", "Split note");
    noteInput.value = note;
    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "split-remove-btn";
    removeBtn.textContent = "\xD7";
    removeBtn.setAttribute("aria-label", "Remove split");
    removeBtn.addEventListener("click", () => {
      rowEl.remove();
      updateTotals();
    });
    amountInput.addEventListener("input", () => {
      amountInput.dataset.auto = "0";
      const inputs = getRowInputs();
      if (inputs.length === 2 && inputs[0].amountInput === amountInput) {
        const firstVal = Number.parseFloat(amountInput.value);
        if (Number.isFinite(firstVal) && inputs[1].amountInput.dataset.auto === "1") {
          const rem = Math.round((targetMagnitude - firstVal) * 100) / 100;
          inputs[1].amountInput.value = rem > 0 ? rem.toFixed(2) : "";
        }
      }
      showError(null);
      updateTotals();
    });
    rowEl.append(select, amountInput, noteInput, removeBtn);
    rowsContainer.appendChild(rowEl);
    updateTotals();
  };
  document.querySelectorAll(".split-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const accountId = btn.dataset.accountId ?? "";
      const txId = btn.dataset.transactionId ?? "";
      if (!accountId || !txId) return;
      currentAccountId = accountId;
      currentTxId = txId;
      showError(null);
      try {
        const res = await fetch(
          `/api/transactions/${encodeURIComponent(accountId)}/${encodeURIComponent(txId)}/splits`
        );
        const data = await res.json();
        if (!res.ok || "error" in data) {
          throw new Error("error" in data ? data.error : "Could not load splits.");
        }
        txSign = data.amount < 0 ? -1 : 1;
        targetMagnitude = Math.round(Math.abs(data.amount) * 100) / 100;
        const kindLabel = data.amount < 0 ? "Expense" : "Income/Refund";
        txMeta.textContent = `${data.description} (${data.date}) \u2014 ${kindLabel} ${formatMoney(targetMagnitude)}`;
        rowsContainer.innerHTML = "";
        if (data.splits.length >= 2) {
          unsplitBtn.hidden = false;
          for (const s of data.splits) {
            const mag = Math.round(s.amount * txSign * 100) / 100;
            addSplitRow(s.category_id, mag.toFixed(2), s.note);
          }
        } else {
          unsplitBtn.hidden = true;
          addSplitRow(data.category_id, "", "");
          addSplitRow(null, "", "");
          const inputs = getRowInputs();
          if (inputs[1]) inputs[1].amountInput.dataset.auto = "1";
        }
        updateTotals();
        modal.showModal();
      } catch (err) {
        window.alert(err instanceof Error ? err.message : "Could not load transaction splits.");
      }
    });
  });
  addBtn.addEventListener("click", () => {
    const inputs = getRowInputs();
    let allocated = 0;
    for (const { amountInput } of inputs) {
      const val = Number.parseFloat(amountInput.value);
      if (Number.isFinite(val)) allocated += val;
    }
    const remaining = Math.round((targetMagnitude - allocated) * 100) / 100;
    addSplitRow(null, remaining > 0 ? remaining.toFixed(2) : "", "");
  });
  cancelBtn.addEventListener("click", () => modal.close());
  closeBtn.addEventListener("click", () => modal.close());
  saveBtn.addEventListener("click", async () => {
    showError(null);
    const inputs = getRowInputs();
    const splits = inputs.map(({ select, amountInput, noteInput }) => ({
      category_id: select.value ? Number(select.value) : null,
      amount: Math.round(Number.parseFloat(amountInput.value) * txSign * 100) / 100,
      note: noteInput.value.trim()
    }));
    saveBtn.disabled = true;
    try {
      const res = await fetch(
        `/transactions/${encodeURIComponent(currentAccountId)}/${encodeURIComponent(currentTxId)}/splits`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
          body: JSON.stringify({ splits })
        }
      );
      const result = await res.json();
      if (!res.ok) throw new Error(result.error ?? "Failed to save splits.");
      window.location.reload();
    } catch (err) {
      showError(err instanceof Error ? err.message : "Failed to save splits.");
      updateTotals();
    }
  });
  unsplitBtn.addEventListener("click", async () => {
    showError(null);
    unsplitBtn.disabled = true;
    try {
      const res = await fetch(
        `/transactions/${encodeURIComponent(currentAccountId)}/${encodeURIComponent(currentTxId)}/splits`,
        {
          method: "DELETE",
          headers: { "X-Requested-With": "fetch" }
        }
      );
      const result = await res.json();
      if (!res.ok) throw new Error(result.error ?? "Failed to remove splits.");
      window.location.reload();
    } catch (err) {
      showError(err instanceof Error ? err.message : "Failed to remove splits.");
      unsplitBtn.disabled = false;
    }
  });
}
initCategoryDropdown();
initDateFilters();
initCategoryEditing();
initTransactionSplitting();
initTrend();
var pie = document.querySelector(".spend canvas");
if (pie) {
  const entries = Array.from(document.querySelectorAll(".legend li"));
  const initial = entries.map((entry) => ({
    name: entry.textContent?.split(":")[0] ?? "",
    amount: Number(entry.textContent?.match(/\$([\d,]+(?:\.\d+)?)/)?.[1]?.replaceAll(",", "") ?? 0),
    percent: 0,
    color: getComputedStyle(entry.querySelector(".swatch")).backgroundColor
  }));
  drawPie(pie, initial);
  window.addEventListener("resize", () => drawPie(pie, initial));
}
