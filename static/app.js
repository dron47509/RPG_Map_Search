const searchInput = document.getElementById("search-input");
const searchBtn = document.getElementById("search-btn");
const refreshBtn = document.getElementById("refresh-btn");
const resultsContainer = document.getElementById("results-container");
const previewImage = document.getElementById("preview-image");
const previewTitle = document.getElementById("preview-title");
const previewCaption = document.getElementById("preview-caption");
const previewPath = document.getElementById("preview-path");
const previewTags = document.getElementById("preview-tags");
const previewAntiTags = document.getElementById("preview-anti-tags");
const applyTagBtn = document.getElementById("apply-tag-btn");
const applyAntiTagBtn = document.getElementById("apply-anti-tag-btn");
const loadMoreBtn = document.getElementById("load-more-btn");
const modeButtons = document.querySelectorAll(".mode-btn");

let currentResults = [];
let selectedIds = new Set();
let currentPreview = null;
let groupedResults = [];
let renderedGroupCount = 0;
let previewInitialized = false;
let searchMode = "folder";
const GROUP_CHUNK = 5;

async function searchMaps(query) {
  const params = new URLSearchParams({ q: query, limit: "30", mode: searchMode });
  const response = await fetch(`/api/search?${params.toString()}`);
  if (!response.ok) {
    throw new Error("Ошибка поиска");
  }
  return response.json();
}

async function rescanIndex() {
  refreshBtn.disabled = true;
  refreshBtn.textContent = "Обновляем...";
  try {
    const response = await fetch("/api/rescan", { method: "POST" });
    const data = await response.json();
    if (data.status === "ok") {
      alert("Индекс обновлен");
    } else {
      alert(`Ошибка: ${data.detail || "неизвестная"}`);
    }
  } catch (err) {
    alert("Не удалось обновить индекс");
  } finally {
    refreshBtn.disabled = false;
    refreshBtn.textContent = "Обновить индекс";
  }
}

function renderResults(maps) {
  currentResults = maps;
  selectedIds = new Set();
  resultsContainer.innerHTML = "";
  groupedResults = [];
  renderedGroupCount = 0;
  previewInitialized = false;

  if (!maps.length) {
    resultsContainer.innerHTML = `<div class="empty">Ничего не найдено.</div>`;
    resetPreview();
    updateLoadMoreVisibility();
    return;
  }

  if (searchMode === "image") {
    renderFlatResults(maps);
    updateLoadMoreVisibility();
    return;
  }

  const grouped = maps.reduce((acc, map) => {
    const key = map.folder || "Без папки";
    acc[key] = acc[key] || [];
    acc[key].push(map);
    return acc;
  }, {});

  const groups = Object.entries(grouped).map(([folder, items]) => ({
    folder,
    items,
    maxScore: Math.max(...items.map((m) => m.score ?? 0)),
  }));

  groups.sort((a, b) => b.maxScore - a.maxScore);

  groupedResults = groups;
  renderMoreGroups();
  updateLoadMoreVisibility();
}

function renderFlatResults(maps) {
  const grid = document.createElement("div");
  grid.className = "results-grid";

  maps.forEach((item) => {
    const card = document.createElement("div");
    card.className = "variant-card";
    card.dataset.id = item.id;

    const img = document.createElement("img");
    img.className = "variant-thumb";
    img.loading = "lazy";
    img.src = `/api/maps/${item.id}/thumb`;
    img.alt = item.title || item.variant_name;

    const caption = document.createElement("div");
    caption.className = "variant-caption";
    caption.textContent = item.title || item.variant_name;

    const selectToggle = document.createElement("button");
    selectToggle.type = "button";
    selectToggle.className = "select-toggle";
    selectToggle.textContent = "✓";
    selectToggle.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleSelection(item.id, card);
    });

    card.appendChild(img);
    card.appendChild(caption);
    card.appendChild(selectToggle);

    if (selectedIds.has(item.id)) {
      card.classList.add("marked");
    }

    card.addEventListener("click", () => {
      document
        .querySelectorAll(".variant-card.selected")
        .forEach((c) => c.classList.remove("selected"));
      card.classList.add("selected");
      showPreview(item);
    });

    if (!previewInitialized) {
      card.classList.add("selected");
      showPreview(item);
      previewInitialized = true;
    }

    grid.appendChild(card);
  });

  resultsContainer.appendChild(grid);
}

async function handleSearch() {
  const query = searchInput.value.trim();
  if (!query) {
    renderResults([]);
    return;
  }

  searchBtn.disabled = true;
  searchBtn.textContent = "Поиск...";
  try {
    const maps = await searchMaps(query);
    renderResults(maps);
  } catch (err) {
    alert("Ошибка выполнения поиска");
  } finally {
    searchBtn.disabled = false;
    searchBtn.textContent = "Искать";
  }
}

function showPreview(map) {
  currentPreview = map;
  previewImage.src = `/api/maps/${map.id}/file`;
  previewImage.alt = map.title || map.variant_name;
  const title = map.title || map.variant_name;
  const location = map.folder ? ` / ${map.folder}` : "";
  previewTitle.textContent = `${title}${location}`;
  previewCaption.textContent = map.caption || "Описание отсутствует.";
  previewPath.textContent = map.path;
  renderPreviewTags(map);
  renderPreviewAntiTags(map);
}

function resetPreview() {
  previewImage.src = "";
  previewTitle.textContent = "Ничего не выбрано";
  previewCaption.textContent = "Введите запрос, чтобы увидеть карты.";
  previewPath.textContent = "";
  previewTags.innerHTML = "";
  previewAntiTags.innerHTML = "";
}

searchBtn.addEventListener("click", handleSearch);
refreshBtn.addEventListener("click", rescanIndex);
modeButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    const mode = btn.dataset.mode;
    if (!mode || mode === searchMode) return;
    searchMode = mode;
    modeButtons.forEach((button) => {
      button.classList.toggle("active", button.dataset.mode === searchMode);
    });
    if (searchInput.value.trim()) {
      handleSearch();
    }
  });
});

searchInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    handleSearch();
  }
});
loadMoreBtn?.addEventListener("click", () => {
  renderMoreGroups();
});

applyTagBtn.addEventListener("click", async () => {
  const tag = searchInput.value.trim();
  if (!tag) {
    alert("Введите текст для тега");
    return;
  }
  if (selectedIds.size === 0) {
    alert("Выберите хотя бы одну карту");
    return;
  }
  try {
    await applyTagToIds(Array.from(selectedIds), false);
    clearSelections();
  } catch (err) {
    // handled in applyTagToIds
  }
});

applyAntiTagBtn.addEventListener("click", async () => {
  const tag = searchInput.value.trim();
  if (!tag) {
    alert("Введите текст для антитега");
    return;
  }
  if (selectedIds.size === 0) {
    alert("Выберите хотя бы одну карту");
    return;
  }
  try {
    await applyTagToIds(Array.from(selectedIds), true);
    clearSelections();
  } catch (err) {
    // handled in applyTagToIds
  }
});

async function applyTagToIds(ids, isAnti, folderLabel) {
  const tag = searchInput.value.trim();
  if (!tag) {
    alert(`Введите текст для ${isAnti ? "антитега" : "тега"}`);
    throw new Error("no-tag");
  }
  if (!ids.length) {
    alert("Нет карт для обновления");
    throw new Error("no-ids");
  }
  const endpoint = isAnti ? "/api/maps/antitags" : "/api/maps/tags";
  try {
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids, tag }),
    });
    const data = await resp.json();
    if (resp.ok) {
      alert(
        `${isAnti ? "Антитег" : "Тег"} добавлен ${data.updated} картам${
          folderLabel ? ` в "${folderLabel}"` : ""
        }`
      );
      currentResults = currentResults.map((m) => {
        if (!ids.includes(m.id)) return m;
        const list = parseTags(isAnti ? m.anti_tags : m.tags);
        if (!list.includes(tag)) {
          list.push(tag);
        }
        return {
          ...m,
          [isAnti ? "anti_tags" : "tags"]: list.join(", "),
        };
      });
      if (currentPreview && ids.includes(currentPreview.id)) {
        const list = parseTags(isAnti ? currentPreview.anti_tags : currentPreview.tags);
        if (!list.includes(tag)) {
          list.push(tag);
          if (isAnti) {
            currentPreview.anti_tags = list.join(", ");
            renderPreviewAntiTags(currentPreview);
          } else {
            currentPreview.tags = list.join(", ");
            renderPreviewTags(currentPreview);
          }
        }
      }
    } else {
      alert(`Ошибка: ${data.detail || "неизвестная"}`);
    }
  } catch (err) {
    alert("Ошибка запроса");
  }
}

function toggleSelection(id, card) {
  const targetState = !selectedIds.has(id);
  setSelection(id, card, targetState);
}

function setSelection(id, card, shouldSelect) {
  if (shouldSelect) {
    selectedIds.add(id);
    card.classList.add("marked");
  } else {
    selectedIds.delete(id);
    card.classList.remove("marked");
  }
}

function renderPreviewTags(map) {
  renderTagList(previewTags, parseTags(map.tags), "Тегов нет", (tag) =>
    removeTag(map, tag)
  );
}

function renderPreviewAntiTags(map) {
  renderTagList(
    previewAntiTags,
    parseTags(map.anti_tags),
    "Антитегов нет",
    (tag) => removeAntiTag(map, tag),
    true
  );
}

function parseTags(tags) {
  if (!tags) return [];
  return tags
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
}

async function removeTag(map, tag) {
  try {
    const resp = await fetch(`/api/maps/${map.id}/tags/remove`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tag }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      alert(`Ошибка: ${data.detail || "неизвестная"}`);
      return;
    }
    map.tags = data.tags;
    // update currentResults entry
    currentResults = currentResults.map((m) =>
      m.id === map.id ? { ...m, tags: data.tags } : m
    );
    renderPreviewTags(map);
  } catch (err) {
    alert("Ошибка при удалении тега");
  }
}

async function removeAntiTag(map, tag) {
  try {
    const resp = await fetch(`/api/maps/${map.id}/antitags/remove`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tag }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      alert(`Ошибка: ${data.detail || "неизвестная"}`);
      return;
    }
    map.anti_tags = data.tags;
    currentResults = currentResults.map((m) =>
      m.id === map.id ? { ...m, anti_tags: data.tags } : m
    );
    renderPreviewAntiTags(map);
  } catch (err) {
    alert("Ошибка при удалении антитега");
  }
}

function renderTagList(container, tags, emptyText, onRemove, isAnti = false) {
  container.innerHTML = "";
  if (!tags.length) {
    const empty = document.createElement("div");
    empty.className = "muted small";
    empty.textContent = emptyText;
    container.appendChild(empty);
    return;
  }
  tags.forEach((tag) => {
    const tagEl = document.createElement("span");
    tagEl.className = `tag-chip${isAnti ? " anti" : ""}`;
    tagEl.textContent = tag;

    const removeBtn = document.createElement("button");
    removeBtn.className = "tag-remove";
    removeBtn.textContent = "×";
    removeBtn.addEventListener("click", async () => {
      await onRemove(tag);
    });

    tagEl.appendChild(removeBtn);
    container.appendChild(tagEl);
  });
}
function renderMoreGroups() {
  if (searchMode !== "folder") return;
  if (renderedGroupCount >= groupedResults.length) return;
  const slice = groupedResults.slice(
    renderedGroupCount,
    renderedGroupCount + GROUP_CHUNK
  );
  slice.forEach((group) => renderGroup(group));
  renderedGroupCount += slice.length;
  updateLoadMoreVisibility();
}

function renderGroup(group) {
  const groupEl = document.createElement("div");
  groupEl.className = "location-group";

  const header = document.createElement("h3");
  header.className = "location-title";
  header.textContent = group.folder;
  const actions = document.createElement("div");
  actions.className = "group-actions";
  const tagAllBtn = document.createElement("button");
  tagAllBtn.type = "button";
  tagAllBtn.className = "group-action-btn";
  tagAllBtn.textContent = "Добавить тег";
  const antiTagAllBtn = document.createElement("button");
  antiTagAllBtn.type = "button";
  antiTagAllBtn.className = "group-action-btn";
  antiTagAllBtn.textContent = "Добавить антитег";
  actions.appendChild(tagAllBtn);
  actions.appendChild(antiTagAllBtn);
  groupEl.appendChild(header);
  groupEl.appendChild(actions);

  const variants = document.createElement("div");
  variants.className = "location-variants";
  const groupCards = [];

  group.items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "variant-card";
    card.dataset.id = item.id;

    const img = document.createElement("img");
    img.className = "variant-thumb";
    img.loading = "lazy";
    img.src = `/api/maps/${item.id}/thumb`;
    img.alt = item.title || item.variant_name;

    const caption = document.createElement("div");
    caption.className = "variant-caption";
    caption.textContent = item.title || item.variant_name;

    card.appendChild(img);
    card.appendChild(caption);

    const selectToggle = document.createElement("button");
    selectToggle.type = "button";
    selectToggle.className = "select-toggle";
    selectToggle.textContent = "✓";
    selectToggle.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleSelection(item.id, card);
    });
    card.appendChild(selectToggle);

    if (selectedIds.has(item.id)) {
      card.classList.add("marked");
    }

    card.addEventListener("click", () => {
      document
        .querySelectorAll(".variant-card.selected")
        .forEach((c) => c.classList.remove("selected"));
      card.classList.add("selected");
      showPreview(item);
    });

    variants.appendChild(card);
    groupCards.push({ card, item });

    if (!previewInitialized) {
      card.classList.add("selected");
      showPreview(item);
      previewInitialized = true;
    }
  });

  groupEl.appendChild(variants);
  resultsContainer.appendChild(groupEl);

  tagAllBtn.addEventListener("click", () =>
    applyTagToIds(
      group.items.map((i) => i.id),
      false,
      group.folder
    )
  );
  antiTagAllBtn.addEventListener("click", () =>
    applyTagToIds(
      group.items.map((i) => i.id),
      true,
      group.folder
    )
  );
}

function updateLoadMoreVisibility() {
  if (!loadMoreBtn) return;
  if (searchMode !== "folder") {
    loadMoreBtn.style.display = "none";
    if (loadMoreBtn.parentElement) {
      loadMoreBtn.parentElement.style.display = "none";
    }
    return;
  }
  const more = renderedGroupCount < groupedResults.length;
  loadMoreBtn.style.display = more ? "inline-flex" : "none";
  if (loadMoreBtn.parentElement) {
    loadMoreBtn.parentElement.style.display = more ? "flex" : "none";
  }
}

function clearSelections() {
  selectedIds.clear();
  document.querySelectorAll(".variant-card.marked").forEach((card) => {
    card.classList.remove("marked");
  });
}
