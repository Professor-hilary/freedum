import htmx from "htmx.org";
import Alpine from "alpinejs";
import MarkdownIt from "markdown-it";
import DOMPurify from "dompurify";
import katex from "katex";
import texmath from "markdown-it-texmath";

import { mountFreedumEditor } from "./editor.js";
import { normalizeMarkdownSource } from "./markdown.js";

// --------------------------------------------------
// Global integrations
// --------------------------------------------------

window.htmx = htmx;
window.Alpine = Alpine;
window.katex = katex;

// --------------------------------------------------
// Shared Markdown and mathematics renderer
// --------------------------------------------------

const markdown = new MarkdownIt({
    html: false,
    linkify: true,
    typographer: true,
    breaks: false,
    xhtmlOut: false,
});

markdown.use(texmath, {
    engine: katex,
    delimiters: "dollars",
    katexOptions: {
        throwOnError: false,
        strict: "warn",
        trust: false,
        output: "htmlAndMathml",
    },
});

function sanitiseHtml(rendered) {
    return DOMPurify.sanitize(rendered, {
        USE_PROFILES: {
            html: true,
            mathMl: true,
        },
    });
}

function sanitiseMarkdown(source) {
    const normalized = normalizeMarkdownSource(source);
    const rendered = markdown.render(normalized);

    return sanitiseHtml(rendered);
}

function sanitiseInlineMarkdown(source) {
    const normalized = normalizeMarkdownSource(source);
    const rendered = markdown.renderInline(normalized);

    return sanitiseHtml(rendered);
}

window.FreedumMarkdown = Object.freeze({
    render: sanitiseMarkdown,
    renderInline: sanitiseInlineMarkdown,
});

// --------------------------------------------------
// Markdown content rendering
// --------------------------------------------------


function renderMarkdownContent(root = document) {
    const elements = [];

    if (
        root instanceof Element &&
        root.matches("[data-markdown-content]")
    ) {
        elements.push(root);
    }

    elements.push(
        ...root.querySelectorAll("[data-markdown-content]"),
    );

    elements.forEach((element) => {
        // Preserve the original Markdown independently of rendered HTML.
        if (!Object.prototype.hasOwnProperty.call(
            element.dataset,
            "markdownSource"
        )) {
            element.dataset.markdownSource = element.textContent ?? "";
        }

        const source = element.dataset.markdownSource;
        const sourceVersion = source;

        // Skip only when this exact source has already been rendered.
        if (
            element.dataset.markdownRendered === "true" &&
            element.dataset.markdownRenderedSource === sourceVersion
        ) {
            return;
        }

        element.innerHTML = window.FreedumMarkdown.render(source);

        element.dataset.markdownRendered = "true";
        element.dataset.markdownRenderedSource = sourceVersion;
    });
}



// --------------------------------------------------
// Freedum writing editor integration
// --------------------------------------------------

function mountWritingEditors(root = document) {
    const editors = [];

    if (
        root instanceof Element &&
        root.matches("[data-freedum-editor]")
    ) {
        editors.push(root);
    }

    editors.push(
        ...root.querySelectorAll("[data-freedum-editor]"),
    );

    editors.forEach((editorRoot) => {
        if (editorRoot.dataset.editorMounted === "true") {
            return;
        }

        mountFreedumEditor(editorRoot);
    });
}

// --------------------------------------------------
// Initial page integrations
// --------------------------------------------------

renderMarkdownContent();
mountWritingEditors();

// --------------------------------------------------
// HTMX dynamic content integrations
// --------------------------------------------------

document.body.addEventListener("htmx:afterSwap", (event) => {
    renderMarkdownContent(event.target);
    mountWritingEditors(event.target);
});

// --------------------------------------------------
// Start Alpine.js
// --------------------------------------------------

Alpine.start();
