// Reads one kind of Canvas page (args.page) as data, for study/canvas.py. Only looks: never clicks.
// Returns { url, ready, ...what the page holds }. `ready` is false while Canvas is still filling it in.
const textOf = (el) => (el ? el.innerText.replace(/\s+/g, " ").trim() : "");
const all = (selector, root = document) => [...root.querySelectorAll(selector)];

// What a professor wrote: its text and its links, both without the "Download ..." buttons Canvas adds.
const withoutButtons = (el) => {
  const buttons = new Set(all(".file_download_btn", el).map(textOf));
  return el.innerText.split("\n").filter((line) => !line.trim() || !buttons.has(line.trim()))
    .join("\n").replace(/\n{3,}/g, "\n\n").trim();
};
const written = (el) => ({
  text: el ? withoutButtons(el) : "",
  links: el ? all("a[href]", el)
    .filter((a) => !a.classList.contains("file_download_btn") && /^https?:/.test(a.href))
    .map((a) => {
      const copy = a.cloneNode(true);
      all(".screenreader-only, svg", copy).forEach((extra) => extra.remove());
      return { title: copy.textContent.replace(/\s+/g, " ").trim(), url: a.href };
    }) : [],
});

const readers = {
  course: () => ({
    ready: !!document.querySelector("#section-tabs"),
    name: document.querySelector("#section-tabs") ? document.title : "",
    tabs: all("#section-tabs a[href]").map((a) => ({ title: textOf(a).replace(/\s+\d+$/, ""), url: a.href })),
    ...written(document.querySelector("#wiki_page_show .user_content, #course_home_content .user_content")),
  }),

  modules: () => {
    const modules = all(".context_module").filter((m) => m.id !== "context_module_blank");
    return {
      ready: modules.length > 0 || !!document.querySelector("#no_context_modules_message"),
      items: modules.flatMap((module) =>
        all("li.context_module_item", module).map((li) => {
          const link = li.querySelector("a.ig-title");
          const id = li.className.match(/\b(?:Attachment|Assignment|WikiPage|Quizzes::Quiz|DiscussionTopic)_(\d+)/);
          return {
            section: module.getAttribute("aria-label") || "",
            classes: [...li.classList],
            id: id ? id[1] : "",
            title: textOf(li.querySelector(".ig-title, .locked_title")) || textOf(li.querySelector(".item_name")),
            url: link && link.getAttribute("href") ? link.href : "",
          };
        })),
    };
  },

  assignments: () => {
    const rows = all("li.assignment");
    return {
      ready: rows.length > 0,
      items: rows.map((row) => ({
        title: textOf(row.querySelector("a.ig-title")),
        url: (row.querySelector("a.ig-title") || {}).href || "",
        type: textOf(row.querySelector(".type_icon, .screenreader-only")),
        // Canvas writes the date twice (once for screen readers): "Due Sep 3 at 11:59pm Sep 3 at 11:59pm"
        due: textOf(row.querySelector(".assignment-date-due")).replace(/^Due (.+?) \1$/, "Due $1"),
      })),
    };
  },

  assignment: () => {
    const body = document.querySelector("#content .description.user_content, " +
      "[data-testid='assignments-2-assignment-description']");
    return { ready: !!body, ...written(body) };
  },

  announcements: () => {
    const rows = all(".ic-announcement-row");
    return {
      ready: rows.length > 0,
      more: !!document.querySelector("[data-testid*='pagination'], [class*='pagination']"),
      items: rows.map((row) => ({
        title: textOf(row.querySelector("h3")).replace(/^unread,\s*/, ""),
        url: (row.querySelector("a.ic-item-row__content-link") || {}).href || "",
        date: textOf(row.querySelector(".ic-item-row__meta-content-timestamp")),
        ...written(row.querySelector(".ic-announcement-row__content")),
      })),
    };
  },

  syllabus: () => {
    const body = document.querySelector("#course_syllabus");
    return { ready: !!body, ...written(body) };
  },

  // All Courses (/courses): every enrollment, with Canvas's Term column. Read for every table on the page,
  // because Canvas's own "current" grouping isn't trustworthy (old terms linger there).
  courses: () => {
    const tables = all("#my_courses_table, #past_enrollments_table, #future_enrollments_table");
    return {
      ready: tables.length > 0,
      items: tables.flatMap((table) => all("tbody tr", table).map((row) => {
        const link = row.querySelector("a[href*='/courses/']");
        const cell = (name) => textOf(row.querySelector(`td[class*='${name}']`));
        return {
          table: table.id,
          name: textOf(row.querySelector(".course-list-course-title-column .name, .course-list-course-title-column")),
          url: link ? link.href : "",
          term: cell("term"),
          role: cell("enrolled-as"),
          published: !/not been published/i.test(row.innerText),
        };
      })),
    };
  },

  // One folder of the Files tab, 25 rows at a time. An empty folder has a table but no "1-3 of 3" line.
  files: () => {
    const rows = all("#content [data-testid='table-row']");
    const shown = textOf(document.querySelector("[data-testid='files-pagination']")).match(/([\d,]+)\s*-\s*([\d,]+) of ([\d,]+)/);
    const [from, to, total] = shown ? shown.slice(1).map((n) => Number(n.replace(/,/g, ""))) : [0, 0, 0];
    return {
      ready: !!shown && rows.length === to - from + 1,
      table: !!document.querySelector("[data-testid='files-table']"),
      loading: !!document.querySelector("#content [role='progressbar'], #content [data-cid*='Spinner']"), from, to, total,
      staff: !!document.querySelector("[data-testid='upload-button'], [data-testid='create-folder-button']"),
      items: rows.map((row) => {
        const link = row.querySelector("[data-testid='table-cell-name'] a[href]");
        const url = link ? new URL(link.href) : null;
        return {
          title: textOf(row.querySelector("[data-testid='table-cell-name']")),
          url: url ? url.href : "",
          id: (url && url.searchParams.get("preview")) || "",
        };
      }),
    };
  },

  page: () => {
    const body = document.querySelector("#wiki_page_show .user_content");
    return { ready: !!body, ...written(body) };
  },
};
return { url: location.href, ...readers[args.page]() };
