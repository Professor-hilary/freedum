import htmx from "htmx.org";
import Alpine from "alpinejs";
import MarkdownIt from "markdown-it";
import DOMPurify from "dompurify";

import { mountFreedumEditor } from "./editor.js";

// --------------------------------------------------
// Global integrations
// --------------------------------------------------

// HTMX
window.htmx = htmx;

// Alpine.js
window.Alpine = Alpine;


// --------------------------------------------------
// Shared Markdown renderer
// --------------------------------------------------
//
// Raw HTML is deliberately disabled. DOMPurify remains
// the final sanitisation layer before rendered markup
// is inserted into the page.
//

const markdown = new MarkdownIt({
    html: false,
    linkify: true,
    typographer: true,
    breaks: false,
    xhtmlOut: false,
});

function sanitiseMarkdown(source) {
    const rendered = markdown.render(String(source ?? ""));

    return DOMPurify.sanitize(rendered, {
        USE_PROFILES: {
            html: true,
        },
    });
}

function sanitiseInlineMarkdown(source) {
    const rendered = markdown.renderInline(String(source ?? ""));

    return DOMPurify.sanitize(rendered, {
        USE_PROFILES: {
            html: true,
        },
    });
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

    // Include the root itself if it is a Markdown element.
    if (
        root instanceof Element &&
        root.matches("[data-markdown-content]")
    ) {
        elements.push(root);
    }

    // Include Markdown elements nested inside the root.
    elements.push(
        ...root.querySelectorAll("[data-markdown-content]")
    );

    elements.forEach((element) => {
        // Avoid rendering the same element more than once.
        if (element.dataset.markdownRendered === "true") {
            return;
        }

        const source = element.textContent ?? "";

        element.innerHTML = window.FreedumMarkdown.render(source);
        element.dataset.markdownRendered = "true";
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
        ...root.querySelectorAll("[data-freedum-editor]")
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


// // Shared Markdown renderer.
// //
// // Raw HTML is deliberately disabled. DOMPurify remains the final
// // sanitisation layer before rendered markup is inserted into the page.
// const markdown = new MarkdownIt({
//     html: false,
//     linkify: true,
//     typographer: true,
//     breaks: false,
//     xhtmlOut: false,
// });
// 
// function sanitiseMarkdown(source) {
//     const rendered = markdown.render(String(source ?? ""));
// 
//     return DOMPurify.sanitize(rendered, {
//         USE_PROFILES: {
//             html: true,
//         },
//     });
// }
// 
// function sanitiseInlineMarkdown(source) {
//     const rendered = markdown.renderInline(String(source ?? ""));
// 
//     return DOMPurify.sanitize(rendered, {
//         USE_PROFILES: {
//             html: true,
//         },
//     });
// }
// 
// window.FreedumMarkdown = Object.freeze({
//     render: sanitiseMarkdown,
//     renderInline: sanitiseInlineMarkdown,
// });
// 
// // Render source text into the shared Markdown presentation.
// function renderMarkdownContent(root = document) {
//     const elements = [];
// 
//     if (
//         root instanceof Element &&
//         root.matches("[data-markdown-content]")
//     ) {
//         elements.push(root);
//     }
// 
//     elements.push(...root.querySelectorAll("[data-markdown-content]"));
// 
//     elements.forEach((element) => {
//         if (element.dataset.markdownRendered === "true") {
//             return;
//         }
// 
//         const source = element.textContent ?? "";
// 
//         element.innerHTML = window.FreedumMarkdown.render(source);
//         element.dataset.markdownRendered = "true";
//     });
// }
