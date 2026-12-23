import { addClearFiltersButton } from "./clear_filters.js";

function setStatus(element, message, state = "") {
  element.textContent = message;
  if (state) {
    element.dataset.state = state;
  } else {
    delete element.dataset.state;
  }
}

function addText(parent, tagName, className, value) {
  const element = document.createElement(tagName);
  if (className) {
    element.className = className;
  }
  element.textContent = value;
  parent.append(element);
  return element;
}

export function initializeReportsDocuments(requestData) {
  const view = document.querySelector("#reports-view");
  const reportForm = document.querySelector("#report-form");
  const reportStatus = document.querySelector("#report-status");
  const reportPreview = document.querySelector("#report-preview");
  const reportTitle = document.querySelector("#report-preview-title");
  const reportSummary = document.querySelector("#report-preview-summary");
  const reportCounts = document.querySelector("#report-preview-counts");
  const reportSections = document.querySelector("#report-preview-sections");
  const reportSource = document.querySelector("#report-source-note");
  const reportExportButtons = document.querySelector("#report-export-buttons");
  const draftForm = document.querySelector("#report-draft-form");
  const draftStatus = document.querySelector("#report-draft-status");
  const draftOutput = document.querySelector("#report-draft-output");
  const draftTitle = document.querySelector("#report-draft-title");
  const draftContent = document.querySelector("#report-draft-content");
  const draftAssumptions = document.querySelector("#report-draft-assumptions");
  const draftDownloadButton = document.querySelector("#report-draft-download");
  const draftAttachments = document.querySelector("#draft-attachments");
  const clearDraftAttachments = document.querySelector("#draft-attachments-clear");
  if (!draftAttachments || !clearDraftAttachments) {
    setStatus(draftStatus, "Restart the application to enable document attachments. Restarting clears temporary records.", "error");
  }
  let latestReportRequest = null;
  let latestDraft = null;

  function reportRequestFromForm(form) {
    const values = Object.fromEntries(new FormData(form).entries());
    const payload = { report_type: values.report_type };
    if (values.start_date || values.end_date) {
      payload.start_date = values.start_date;
      payload.end_date = values.end_date;
    }
    return payload;
  }

  function renderReport(report) {
    const departmentLabel = report.department
      ? `Department: ${report.department}. `
      : "Department not provided in the profile. ";
    reportSummary.dataset.i18nIgnore = "true";
    reportSummary.textContent =
      `${departmentLabel}${report.period.label}. ${report.summary}`;
    const exportLinks = reportExportButtons.querySelectorAll("[data-export-format]");
    for (const link of exportLinks) {
      const parameters = new URLSearchParams({
        ...latestReportRequest,
        export_format: link.dataset.exportFormat,
      });
      link.href = `/api/reports/export?${parameters.toString()}`;
    }
    reportTitle.dataset.i18nIgnore = "true";
    reportTitle.textContent = report.title;
    reportCounts.replaceChildren();
    for (const [label, value] of Object.entries(report.counts)) {
      const item = document.createElement("div");
      item.className = "report-count";
      addText(item, "dt", "", label.replaceAll("_", " "));
      addText(item, "dd", "", String(value));
      reportCounts.append(item);
    }
    reportSections.replaceChildren();
    for (const section of report.sections) {
      const article = document.createElement("section");
      article.className = "report-preview-section";
      addText(article, "h4", "", section.title);
      const list = document.createElement("ul");
      if (section.items.length) {
        for (const item of section.items) {
          addText(list, "li", "", item);
        }
      } else {
        addText(list, "li", "empty-message", "No matching records.");
      }
      article.append(list);
      reportSections.append(article);
    }
    reportSource.replaceChildren();
    const sourceNote = document.createElement("span");
    sourceNote.textContent = report.source_note;
    const downloadNote = document.createElement("span");
    downloadNote.textContent =
      " Downloads are regenerated from current session records at download time.";
    reportSource.append(sourceNote, downloadNote);
    reportPreview.hidden = false;
    reportExportButtons.hidden = false;
  }

  addClearFiltersButton(reportForm, reportForm.querySelector('button[type="submit"]'), "Clear report date filters", () => {
    reportForm.elements.namedItem("start_date").value = "";
    reportForm.elements.namedItem("end_date").value = "";
    setStatus(reportStatus, "Report dates cleared. Generate the report again to update the preview.");
  });

  reportForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = reportRequestFromForm(reportForm);
    if (Boolean(values.start_date) !== Boolean(values.end_date)) {
      setStatus(reportStatus, "Choose both report dates or leave both empty.", "error");
      return;
    }
    const submitButton = reportForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    latestReportRequest = null;
    reportPreview.hidden = true;
    reportExportButtons.hidden = true;
    setStatus(reportStatus, "Preparing a report from this session’s actual records…");
    try {
      const result = await requestData("/api/reports/generate", {
        method: "POST",
        body: JSON.stringify(values),
      });
      latestReportRequest = values;
      renderReport(result.report);
      setStatus(reportStatus, "Report ready. It reflects records available at generation time.", "success");
    } catch (error) {
      setStatus(
        reportStatus,
        error instanceof Error ? error.message : "Unable to generate the report.",
        "error",
      );
    } finally {
      submitButton.disabled = false;
    }
  });

  draftForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(draftForm).entries());
    const reportValues = reportRequestFromForm(reportForm);
    const payload = {
      ...reportValues,
      purpose: values.purpose,
      instructions: values.instructions,
    };
    const submitButton = draftForm.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    setStatus(draftStatus, "Preparing an unapproved draft…");
    try {
      let body = JSON.stringify(payload);
      if (draftAttachments?.files.length) {
        body = new FormData();
        for (const [key, value] of Object.entries(payload)) {
          body.append(key, value);
        }
        for (const file of draftAttachments.files) {
          body.append("files", file);
        }
      }
      const result = await requestData("/api/reports/draft", {
        method: "POST",
        body,
      });
      latestDraft = result.draft;
      draftTitle.value = result.draft.title;
      draftContent.value = result.draft.content;
      draftAssumptions.replaceChildren();
      for (const assumption of result.draft.assumptions) {
        addText(draftAssumptions, "li", "", assumption);
      }
      draftOutput.hidden = false;
      draftDownloadButton.hidden = false;
      setStatus(
        draftStatus,
        "AI-generated draft. Review all facts before using it; it has not been sent or saved.",
        "success",
      );
    } catch (error) {
      setStatus(
        draftStatus,
        error instanceof Error ? error.message : "Unable to prepare the draft.",
        "error",
      );
    } finally {
      submitButton.disabled = false;
    }
  });

  clearDraftAttachments?.addEventListener("click", () => {
    draftAttachments.value = "";
    setStatus(draftStatus, "Selected files cleared.");
  });

  draftDownloadButton.addEventListener("click", () => {
    if (!latestDraft) {
      return;
    }
    const form = document.createElement("form");
    form.method = "post";
    form.action = "/api/reports/draft/export";
    if (!draftTitle.reportValidity() || !draftContent.reportValidity()) return;
    for (const [name, value] of Object.entries({ title: draftTitle.value, content: draftContent.value })) {
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = name;
      input.value = value;
      form.append(input);
    }
    document.body.append(form);
    form.submit();
    form.remove();
  });

  return {
    load() {
      view.hidden = false;
    },
    closeDialogs() {},
  };
}
