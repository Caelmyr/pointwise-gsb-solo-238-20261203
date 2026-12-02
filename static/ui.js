export function by(id) {
  return document.getElementById(id);
}

export function elem(tag, text = null, className = null) {
  const element = document.createElement(tag);
  if (text !== null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

export function show(node, on) {
  node.hidden = !on;
}

export function text(id, value) {
  by(id).textContent = value;
}

export function format(value, digits = 3) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value !== "number") return String(value);
  return new Intl.NumberFormat("en", {maximumFractionDigits: digits}).format(value);
}

export async function request(path, method = "GET", fileOrJson) {
  const params = {method, cache:"no-store"};
  if (fileOrJson instanceof FormData) {
    params.body = fileOrJson;
  } else if (fileOrJson !== undefined) {
    params.headers = {"Content-Type":"application/json"};
    params.body = JSON.stringify(fileOrJson);
  }
  const response = await fetch(path, params);
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error || ("Request failed (" + response.status + ")."));
  }
  return response.json();
}

export function notice(message, error = false) {
  const node = by("notices");
  node.classList.toggle("error", error);
  text("notices", message || "");
  show(node, Boolean(message));
}

export function formFile(file) {
  const form = new FormData();
  form.set("file", file);
  return form;
}

export function addSelect(select, items, chosen) {
  let selected = false;
  select.replaceChildren(...items.map(item => {
    const child = elem("option", item.title);
    child.value = item.id;
    if (item.id === chosen) {
      child.selected = true;
      selected = true;
    }
    return child;
  }));
  if (!selected && items.length) select.value = items[0].id;
  return select;
}

export function readRow(label, value, suffix = "") {
  const row = elem("div", null, "read-row");
  const left = elem("span", label);
  const right = elem("strong", format(value) + (value !== null ? suffix : ""), "read-value");
  row.append(left, right);
  return row;
}

export function table(headers, rows) {
  if (!rows.length) return elem("p", "No matching measurement rows.", "data-note");
  const wrapper = elem("div", null, "data-table-wrap");
  const grid = elem("table", null, "data-table");
  const thead = elem("thead");
  const headRow = elem("tr");
  headRow.append(...headers.map(label => elem("th", label)));
  thead.append(headRow);
  const body = elem("tbody");
  for (const row of rows) {
    const line = elem("tr");
    line.append(...row.map(value => elem("td", format(value))));
    body.append(line);
  }
  grid.append(thead, body);
  wrapper.append(grid);
  return wrapper;
}

export function setLink(id, url) {
  const node = by(id);
  if (url) {
    node.setAttribute("href", url);
    node.removeAttribute("aria-disabled");
  } else {
    node.removeAttribute("href");
    node.setAttribute("aria-disabled", "true");
  }
}
