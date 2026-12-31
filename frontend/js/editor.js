import { wrapIn } from "prosemirror-commands";
import {
    looksLikeMarkdown,
    normalizeMarkdownSource,
} from "./markdown.js";
import {
    wrapInList,
    liftListItem,
    splitListItem,
    sinkListItem,
} from "prosemirror-schema-list";
import { EditorState } from "prosemirror-state";
import { EditorView } from "prosemirror-view";
import { history, undo, redo } from "prosemirror-history";
import {
    baseKeymap,
    chainCommands,
    setBlockType,
    toggleMark,
} from "prosemirror-commands";
import { keymap } from "prosemirror-keymap";
import {
    defaultMarkdownParser,
    defaultMarkdownSerializer,
} from "prosemirror-markdown";

const schema = defaultMarkdownParser.schema;

function countWords(text) {
    const trimmed = text.trim();
    return trimmed ? trimmed.split(/\s+/u).length : 0;
}

function activeMark(state, markType) {
    const { from, $from, to, empty } = state.selection;

    if (empty) {
        return Boolean(markType.isInSet(state.storedMarks || $from.marks()));
    }

    return state.doc.rangeHasMark(from, to, markType);
}

function activeNode(state, nodeType, attrs = {}) {
    const { $from } = state.selection;

    for (let depth = $from.depth; depth >= 0; depth -= 1) {
        const node = $from.node(depth);

        if (node.type !== nodeType) continue;

        return Object.entries(attrs).every(
            ([key, value]) => node.attrs[key] === value,
        );
    }

    return false;
}

function markdownFromDocument(doc) {
    return defaultMarkdownSerializer.serialize(doc);
}

function createKeymap() {
    const paragraph = schema.nodes.paragraph;
    const heading = schema.nodes.heading;
    const listItem = schema.nodes.list_item;

    return keymap({
        "Mod-b": toggleMark(schema.marks.strong),
        "Mod-i": toggleMark(schema.marks.em),
        "Mod-`": toggleMark(schema.marks.code),

        "Mod-Alt-1": setBlockType(heading, { level: 1 }),
        "Mod-Alt-2": setBlockType(heading, { level: 2 }),
        "Mod-Alt-3": setBlockType(heading, { level: 3 }),
        "Mod-Alt-0": setBlockType(paragraph),

        "Mod-Shift-7": wrapInList(schema.nodes.ordered_list),
        "Mod-Shift-8": wrapInList(schema.nodes.bullet_list),

        "Mod-z": undo,
        "Mod-Shift-z": redo,
        "Mod-y": redo,

        "Enter": splitListItem(listItem),
        "Tab": sinkListItem(listItem),
        "Shift-Tab": liftListItem(listItem),
    });
}

function updateMetrics(root, view) {
    const text = view.state.doc.textContent;
    const words = countWords(text);
    const characters = text.length;
    const readingMinutes = Math.max(1, Math.ceil(words / 200));

    const wordCount = root.querySelector("[data-editor-words]");
    const characterCount = root.querySelector("[data-editor-characters]");
    const readingTime = root.querySelector("[data-editor-reading-time]");

    if (wordCount) wordCount.textContent = words.toLocaleString();
    if (characterCount) {
        characterCount.textContent = characters.toLocaleString();
    }
    if (readingTime) {
        readingTime.textContent = `${readingMinutes} min read`;
    }
}

function updateToolbar(root, state) {
    const controls = root.querySelectorAll("[data-editor-action]");

    controls.forEach((control) => {
        const action = control.dataset.editorAction;

        let active = false;

        if (action === "bold") {
            active = activeMark(state, schema.marks.strong);
        } else if (action === "italic") {
            active = activeMark(state, schema.marks.em);
        } else if (action === "code") {
            active = activeMark(state, schema.marks.code);
        } else if (action === "heading-1") {
            active = activeNode(state, schema.nodes.heading, { level: 1 });
        } else if (action === "heading-2") {
            active = activeNode(state, schema.nodes.heading, { level: 2 });
        } else if (action === "heading-3") {
            active = activeNode(state, schema.nodes.heading, { level: 3 });
        }

        control.setAttribute("aria-pressed", String(active));
        control.classList.toggle("is-active", active);
    });
}

function mountPreview(root, markdown) {
    const preview = root.querySelector("[data-editor-preview]");

    if (!preview || !window.FreedumMarkdown) return;

    preview.innerHTML = window.FreedumMarkdown.render(markdown);
}

function syncSource(root, textarea, view) {
    const markdown = markdownFromDocument(view.state.doc);

    textarea.value = markdown;
    textarea.dispatchEvent(new Event("input", { bubbles: true }));

    updateMetrics(root, view);

    return markdown;
}

// function scheduleDerivedStateSync(root, textarea, view) {
//     window.clearTimeout(derivedStateTimer);
// 
//     derivedStateTimer = window.setTimeout(() => {
//         derivedStateTimer = null;
//         syncSource(root, textarea, view);
//     }, 350);
// }

export function mountFreedumEditor(root) {
    const textarea = root.querySelector("[data-editor-source]");
    const surface = root.querySelector("[data-editor-surface]");

    if (!textarea || !surface || root.dataset.editorMounted === "true") {
        return () => {};
    }

    root.dataset.editorMounted = "true";

    let dirty = false;
    let currentMode = "write";
    let savedSelection = null;
    let derivedStateTimer = null;

    function scheduleDerivedStateSync() {
        window.clearTimeout(derivedStateTimer);
    
        derivedStateTimer = window.setTimeout(() => {
            derivedStateTimer = null;
            syncSource(root, textarea, view);
        }, 350);
    }

    const linkPanel = root.querySelector("[data-editor-link-panel]");
    const linkInput = root.querySelector("[data-editor-link-url]");

    const initialContent = textarea.value.trim()
        ? defaultMarkdownParser.parse(textarea.value)
        : schema.topNodeType.createAndFill();

    const state = EditorState.create({
        doc: initialContent,
        plugins: [
            history(),
            createKeymap(),
            keymap(baseKeymap),
        ],
    });

    function handleMarkdownPaste(editorView, event) {
        const source = event.clipboardData?.getData("text/plain");
    
        if (!source || !looksLikeMarkdown(source)) {
            return false;
        }
    
        const normalized = normalizeMarkdownSource(source);
    
        let parsed;
    
        try {
            parsed = defaultMarkdownParser.parse(normalized);
        } catch {
            return false;
        }
    
        if (!parsed || parsed.content.size === 0) {
            return false;
        }
    
        const transaction = editorView.state.tr
            .replaceSelection(parsed.slice(0))
            .scrollIntoView();
    
        editorView.dispatch(transaction);
    
        return true;
    }

    const view = new EditorView(surface, {
        state,

        dispatchTransaction(transaction) {
            const nextState = view.state.apply(transaction);
            view.updateState(nextState);
        
            if (transaction.docChanged) {
                dirty = true;
                scheduleDerivedStateSync();
            }
        
            if (
                transaction.docChanged ||
                transaction.selectionSet ||
                transaction.storedMarksSet
            ) {
                updateToolbar(root, nextState);
            }
        },

        attributes: {
            class: "freedum-editor-document",
            role: "textbox",
            "aria-multiline": "true",
            "aria-label": "Article body",
            spellcheck: "true",
        },

        handlePaste: handleMarkdownPaste,
    });

    function dispatch(command) {
        command(view.state, view.dispatch, view);
        view.focus();
    }

    function showLinkPanel() {
        savedSelection = view.state.selection.getBookmark();

        if (linkPanel) {
            linkPanel.hidden = false;
            linkInput?.focus();
        }
    }

    function applyLink() {
        const href = linkInput?.value.trim();

        if (!href || !schema.marks.link) return;

        let url;

        try {
            url = new URL(href, window.location.origin);
        } catch {
            return;
        }

        if (!["http:", "https:", "mailto:"].includes(url.protocol)) {
            return;
        }

        if (savedSelection) {
            const selection = savedSelection.resolve(view.state.doc);
        
            let transaction = view.state.tr.setSelection(selection);
        
            const linkMark = schema.marks.link.create({ href });
        
            if (selection.empty) {
                transaction = transaction.addStoredMark(linkMark);
            } else {
                transaction = transaction.addMark(
                    selection.from,
                    selection.to,
                    linkMark,
                );
            }
        
            view.dispatch(transaction);
        }

        if (linkPanel) linkPanel.hidden = true;
        if (linkInput) linkInput.value = "";

        savedSelection = null;
        view.focus();
    }

    function handleToolbarClick(event) {
        const control = event.target.closest("[data-editor-action]");

        if (!control || !root.contains(control)) return;

        const toggleList = (listType) => {
            const listItem = schema.nodes.list_item;
        
            if (activeNode(view.state, listType)) {
                dispatch(liftListItem(listItem));
            } else {
                dispatch(wrapInList(listType));
            }
        };
        
        const actions = {
            bold: () => dispatch(toggleMark(schema.marks.strong)),
            italic: () => dispatch(toggleMark(schema.marks.em)),
            code: () => dispatch(toggleMark(schema.marks.code)),
        
            "heading-1": () =>
                dispatch(setBlockType(schema.nodes.heading, { level: 1 })),
        
            "heading-2": () =>
                dispatch(setBlockType(schema.nodes.heading, { level: 2 })),
        
            "heading-3": () =>
                dispatch(setBlockType(schema.nodes.heading, { level: 3 })),
        
            paragraph: () =>
                dispatch(setBlockType(schema.nodes.paragraph)),
        
            "bullet-list": () => toggleList(schema.nodes.bullet_list),
            "ordered-list": () => toggleList(schema.nodes.ordered_list),
        
            blockquote: () => dispatch(wrapIn(schema.nodes.blockquote)),
        
            link: showLinkPanel,
            undo: () => dispatch(undo),
            redo: () => dispatch(redo),
        };

        const action = actions[control.dataset.editorAction];

        if (action) action();
    }

    function handleModeClick(event) {
        const control = event.target.closest("[data-editor-mode]");

        if (!control || !root.contains(control)) return;

        const mode = control.dataset.editorMode;
        const editorPane = root.querySelector("[data-editor-write-pane]");
        const previewPane = root.querySelector("[data-editor-preview-pane]");

        if (!["write", "preview"].includes(mode)) return;

        currentMode = mode;

        if (editorPane) editorPane.hidden = mode !== "write";
        if (previewPane) previewPane.hidden = mode !== "preview";

        root.querySelectorAll("[data-editor-mode]").forEach((button) => {
            button.setAttribute(
                "aria-pressed",
                String(button.dataset.editorMode === mode),
            );
        });

        if (mode === "preview") {
            window.clearTimeout(derivedStateTimer);
            derivedStateTimer = null;
        
            const markdown = syncSource(root, textarea, view);
            mountPreview(root, markdown);
        } else {
            view.focus();
        }
    }

    function handleLinkSubmit(event) {
        const control = event.target.closest("[data-editor-link-apply]");
    
        if (!control || !root.contains(control)) return;
    
        event.preventDefault();
        applyLink();
    }
    
    function handleLinkCancel(event) {
        const control = event.target.closest("[data-editor-link-cancel]");
    
        if (!control || !root.contains(control)) return;
    
        event.preventDefault();
    
        if (linkPanel) linkPanel.hidden = true;
        if (linkInput) linkInput.value = "";
    
        savedSelection = null;
        view.focus();
    }

    function handleFormSubmit() {
        window.clearTimeout(derivedStateTimer);
        derivedStateTimer = null;
    
        syncSource(root, textarea, view);
        dirty = false;
    }

    function handleBeforeUnload(event) {
        if (!dirty) return;

        event.preventDefault();
        event.returnValue = "";
    }

    function handleToolbarMouseDown(event) {
        if (event.target.closest("[data-editor-action]")) {
            event.preventDefault();
        }
    }
    
    root.addEventListener("mousedown", handleToolbarMouseDown);

    root.addEventListener("click", handleToolbarClick);
    root.addEventListener("click", handleModeClick);
    root.addEventListener("click", handleLinkSubmit);
    root.addEventListener("click", handleLinkCancel);

    const form = root.closest("form");
    form?.addEventListener("submit", handleFormSubmit);

    window.addEventListener("beforeunload", handleBeforeUnload);

    updateToolbar(root, view.state);
    updateMetrics(root, view);
    // mountPreview(root, textarea.value);

    return function destroy() {
        window.removeEventListener("beforeunload", handleBeforeUnload);

        root.removeEventListener("click", handleToolbarClick);
        root.removeEventListener("click", handleModeClick);
        root.removeEventListener("click", handleLinkSubmit);
        root.removeEventListener("click", handleLinkCancel);
        root.removeEventListener("mousedown", handleToolbarMouseDown);

        form?.removeEventListener("submit", handleFormSubmit);

		window.clearTimeout(derivedStateTimer);
		derivedStateTimer = null;
        view.destroy();
        delete root.dataset.editorMounted;
    };
}
