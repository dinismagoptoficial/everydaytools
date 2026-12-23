import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, PDFPageProxy } from "pdfjs-dist";
import {
  Type,
  PenLine,
  Highlighter,
  Underline,
  Square,
  ImagePlus,
  Undo2,
  Redo2,
  Trash2,
  Layers,
  EyeOff,
  Search,
  PanelRight,
  TextCursorInput,
  Maximize2,
  Minimize2,
  ZoomIn,
  ZoomOut,
  Replace,
  Move,
} from "lucide-react";
import { api, csrfToken, uploadFile } from "./api";
import { loadPdf, pageImages, type PageImage } from "./pdf";
import { useText } from "./i18n";

type Run = {
  text: string;
  x: number;
  y: number;
  w: number;
  h: number;
  size: number;
};
type Mark = {
  page: number;
  type: string;
  x: number;
  y: number;
  w: number;
  h: number;
  text: string;
  size: number;
  color: string;
  data?: string;
  points?: number[][];
  background?: string;
  action?: string;
  sourceRun?: Run;
  sourceRuns?: Run[];
  sourcePicture?: PageImage;
  original?: string;
  wrap?: boolean;
  leading?: number;
  align?: string;
  fromX?: number;
  fromY?: number;
  fromW?: number;
  fromH?: number;
  moved?: boolean;
};
export default function PdfEditor({
  jobId,
  onSave,
  busy,
  bindSave,
}: {
  jobId: string;
  onSave: (data: Record<string, unknown>) => void;
  busy: boolean;
  bindSave?: (save: () => void) => void;
}) {
  const t = useText();
  const canvas = useRef<HTMLCanvasElement>(null),
    area = useRef<HTMLDivElement>(null),
    overlay = useRef<SVGSVGElement>(null),
    fileInput = useRef<HTMLInputElement>(null),
    findInput = useRef<HTMLInputElement>(null);
  const blankCount = useRef(1);
  const [doc, setDoc] = useState<PDFDocumentProxy>(),
    [page, setPage] = useState(1),
    [order, setOrder] = useState<number[]>([]);
  const [marks, setMarks] = useState<Mark[]>([]),
    [undone, setUndone] = useState<Mark[][]>([]),
    [current, setCurrent] = useState<Mark>(),
    [rotations, setRotations] = useState<Record<string, number>>({});
  const [mode, setMode] = useState("text"),
    [text, setText] = useState(""),
    [size, setSize] = useState(16),
    [color, setColor] = useState("#982b3b");
  const [find, setFind] = useState(""),
    [replacement, setReplacement] = useState("");
  const [header, setHeader] = useState(""),
    [footer, setFooter] = useState(""),
    [watermark, setWatermark] = useState(""),
    [numbers, setNumbers] = useState(false),
    [flatten, setFlatten] = useState(false),
    [inserting, setInserting] = useState(false),
    [originalPages, setOriginalPages] = useState(0),
    [extraDoc, setExtraDoc] = useState<PDFDocumentProxy>();
  const [findOpen, setFindOpen] = useState(false);
  const [docOpen, setDocOpen] = useState(() => typeof matchMedia !== "function" || !matchMedia("(max-width: 760px)").matches);
  useEffect(() => {
    const media = matchMedia("(max-width: 760px)");
    const sync = () => {
      if (media.matches) {
        setDocOpen(false);
        setPageMenu(false);
      }
    };
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);
  const [pageMenu, setPageMenu] = useState(false);
  const [password, setPassword] = useState(""),
    [attempt, setAttempt] = useState(0),
    [error, setError] = useState(""),
    [dimensions, setDimensions] = useState({ w: 600, h: 800 }),
    [image, setImage] = useState("");
  const [rendering, setRendering] = useState(true);
  const [runs, setRuns] = useState<Run[]>([]);
  const [editing, setEditing] = useState<{ run: Run; draft: string; runs: Run[] }>();
  const [selected, setSelected] = useState(-1);
  const [dragPage, setDragPage] = useState<number | null>(null);
  const [wide, setWide] = useState(true);
  const [pictures, setPictures] = useState<PageImage[]>([]);
  const [picked, setPicked] = useState(-1);
  const [zoom, setZoom] = useState(1);
  const [live, setLive] = useState("");
  const [pageScale, setPageScale] = useState(1);
  const grab = useRef<{
    index: number;
    x: number;
    y: number;
    pointer: number;
  } | null>(null);
  const resize = useRef<{
    index: number;
    corner: string;
    start: Mark;
    px: number;
    py: number;
    pointer: number;
  } | null>(null);
  const swapPicture = useRef(-1);
  const actionCount = useRef(0);
  const hiddenRuns = useRef<Record<number, Set<string>>>({});
  const hiddenPictures = useRef<Record<number, Set<string>>>({});
  const runKey = (run: Run) =>
    [run.x, run.y, run.w, run.h, run.text].map(String).join(":");
  const pictureKey = (pic: PageImage) =>
    [pic.x, pic.y, pic.w, pic.h].map((value) => value.toFixed(3)).join(":");
  useEffect(() => {
    let disposed = false;
    let loaded: PDFDocumentProxy | undefined;
    loadPdf(`/api/jobs/${jobId}/original/0`, password)
      .then((pdf) => {
        loaded = pdf;
        if (disposed) {
          void pdf.loadingTask.destroy();
          return;
        }
        if (pdf.numPages > 500) {
          setError(
            t(
              "O documento ultrapassa o limite de 500 páginas.",
              "This document exceeds the 500-page limit.",
            ),
          );
          void pdf.loadingTask.destroy();
          return;
        }
        setDoc(pdf);
        setOriginalPages(pdf.numPages);
        setOrder(Array.from({ length: pdf.numPages }, (_, i) => i + 1));
        setError("");
      })
      .catch(() => {
        if (!disposed)
          setError(
            t(
              "Não foi possível abrir o PDF. Se estiver protegido, introduz a palavra-passe.",
              "Could not open this PDF. If protected, enter its password.",
            ),
          );
      });
    return () => {
      disposed = true;
      if (loaded) void loaded.loadingTask.destroy();
    };
  }, [jobId, attempt]);
  useEffect(() => {
    if (!doc) return;
    let disposed = false;
    let task: { cancel: () => void } | undefined;
    setRendering(true);
    setPictures([]);
    setPicked(-1);
    setSelected(-1);
    const source = page > originalPages && extraDoc ? extraDoc : doc;
    const sourcePage = page > originalPages ? page - originalPages : page;
    if (page < 1) {
      const target = canvas.current;
      if (target) {
        target.width = Math.max(1, Math.round(dimensions.w));
        target.height = Math.max(1, Math.round(dimensions.h));
        const context = target.getContext("2d");
        if (context) {
          context.fillStyle = "#ffffff";
          context.fillRect(0, 0, target.width, target.height);
        }
      }
      setRuns([]);
      setRendering(false);
      return;
    }
    source
      .getPage(sourcePage)
      .then(async (p) => {
        if (disposed || !canvas.current) return;
        const original = p.getViewport({ scale: 1 });
        const scale = Math.min(
          1.5,
          1200 / original.width,
          1600 / original.height,
        );
        const viewport = p.getViewport({ scale });
        const target = canvas.current;
        target.width = viewport.width;
        target.height = viewport.height;
        setDimensions({ w: original.width, h: original.height });
        const render = p.render({ canvas: target, viewport });
        task = render;
        try {
          await render.promise;
          if (disposed) return;
          setRendering(false);
          const content = await p.getTextContent();
          if (disposed) return;
          const found: Run[] = [];
          for (const item of content.items) {
            const run = item as {
              str: string;
              transform: number[];
              width: number;
              height: number;
            };
            if (!run.str || !run.str.trim()) continue;
            const size = Math.abs(run.transform[3]) || run.height || 10;
            found.push({
              text: run.str,
              x: run.transform[4],
              y: original.height - run.transform[5] - size,
              w: run.width || run.str.length * size * 0.5,
              h: size * 1.25,
              size,
            });
          }
          const annotations = await p.getAnnotations();
          if (disposed) return;
          for (const item of annotations) {
            if (item.subtype !== "Widget" || item.fieldType !== "Tx" || !item.fieldValue) continue;
            const rect = item.rect as number[];
            const left = Math.min(rect[0], rect[2]);
            const right = Math.max(rect[0], rect[2]);
            const top = Math.max(rect[1], rect[3]);
            const height = Math.abs(rect[3] - rect[1]);
            found.push({
              text: String(item.fieldValue),
              x: left + 2,
              y: original.height - top + 2,
              w: Math.max(8, right - left - 4),
              h: Math.max(10, height - 2),
              size: Math.min(14, Math.max(8, height - 6)),
            });
          }
          setRuns(
            found.filter((run) => !hiddenRuns.current[page]?.has(runKey(run))),
          );
          const bitmaps = await pageImages(p, original.height);
          if (disposed) return;
          // A bitmap covering the whole sheet is a scan: lifting it would only
          // get in the way of the text and marks drawn on top of it.
          setPictures(
            bitmaps
              .filter(
                (b) => b.w * b.h < original.width * original.height * 0.92,
              )
              .filter(
                (pic) => !hiddenPictures.current[page]?.has(pictureKey(pic)),
              ),
          );
        } catch {
          /* Cancelled when changing pages. */
        }
      })
      .catch(() =>
        setError(
          t(
            "Não foi possível mostrar esta página.",
            "Could not display this page.",
          ),
        ),
      );
    return () => {
      disposed = true;
      task?.cancel();
    };
  }, [doc, extraDoc, originalPages, page, dimensions.w, dimensions.h]);
  useEffect(() => {
    const previewable = marks.filter(
      (mark) =>
        mark.page === page &&
        ((mark.type === "replace" && mark.original) || mark.type === "redact"),
    );
    if (!previewable.length || page < 1) {
      setLive("");
      return;
    }
    const timer = window.setTimeout(() => {
      void fetch(`/api/jobs/${jobId}/edit-preview`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-Requested-With": "EverydayTools",
          "X-CSRF-Token": csrfToken(),
        },
        body: JSON.stringify({
          page,
          password,
          annotations: marks.map(
            ({ action, sourceRun, sourceRuns, sourcePicture, ...mark }) => mark,
          ),
        }),
      })
        .then(async (response) => {
          if (!response.ok) throw new Error("preview");
          const blob = await response.blob();
          setLive((previous) => {
            if (previous) URL.revokeObjectURL(previous);
            return URL.createObjectURL(blob);
          });
        })
        .catch(() => setLive(""));
    }, 280);
    return () => window.clearTimeout(timer);
  }, [marks, page, jobId, password]);
  useEffect(() => {
    const node = area.current;
    if (!node) return;
    const measure = () => setPageScale(node.clientWidth / dimensions.w || 1);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [doc, dimensions.w, zoom]);
  const coarse =
    typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;
  // Grips are drawn in page units, so undo the on screen scale to keep them
  // the same size whatever the zoom, and big enough for a fingertip.
  const grip = (coarse ? 22 : 11) / Math.max(pageScale, 0.05);
  const modes = [
    ["edit", TextCursorInput, t("Editar conteúdo", "Edit content")],
    ["text", Type, t("Texto", "Text")],
    ["signature", PenLine, t("Assinatura", "Signature")],
    ["draw", PenLine, t("Desenhar", "Draw")],
    ["highlight", Highlighter, t("Realçar", "Highlight")],
    ["underline", Underline, t("Sublinhar", "Underline")],
    ["strike", Underline, t("Rasurar", "Strike")],
    ["note", Type, t("Nota", "Note")],
    ["link", Type, t("Ligação", "Link")],
    ["rect", Square, t("Retângulo", "Rectangle")],
    ["redact", EyeOff, t("Ocultar", "Redact")],
    ["image", ImagePlus, t("Imagem", "Image")],
  ] as const;
  function behind(run: { x: number; y: number; w: number; h: number }) {
    const target = canvas.current;
    if (!target) return "#ffffff";
    const context = target.getContext("2d", { willReadFrequently: true });
    if (!context) return "#ffffff";
    const sx = target.width / dimensions.w;
    const sy = target.height / dimensions.h;
    const samples: number[][] = [];
    for (const [ox, oy] of [
      [run.x - 3, run.y + run.h / 2],
      [run.x + run.w + 3, run.y + run.h / 2],
      [run.x + run.w / 2, run.y - 3],
      [run.x + run.w / 2, run.y + run.h + 3],
    ]) {
      const px = Math.round(Math.min(Math.max(ox, 0), dimensions.w - 1) * sx);
      const py = Math.round(Math.min(Math.max(oy, 0), dimensions.h - 1) * sy);
      const data = context.getImageData(px, py, 1, 1).data;
      samples.push([data[0], data[1], data[2]]);
    }
    // The lightest neighbour is the page, not a glyph edge or a neighbouring word.
    const best = samples.reduce((a, b) =>
      a[0] + a[1] + a[2] >= b[0] + b[1] + b[2] ? a : b,
    );
    return "#" + best.map((v) => v.toString(16).padStart(2, "0")).join("");
  }

  function ink(run: Run) {
    const target = canvas.current;
    if (!target) return "#111114";
    const context = target.getContext("2d", { willReadFrequently: true });
    if (!context) return "#111114";
    const sx = target.width / dimensions.w;
    const sy = target.height / dimensions.h;
    const left = Math.round(Math.max(run.x, 0) * sx);
    const top = Math.round(Math.max(run.y, 0) * sy);
    const width = Math.max(
      1,
      Math.min(Math.round(run.w * sx), target.width - left),
    );
    const height = Math.max(
      1,
      Math.min(Math.round(run.h * sy), target.height - top),
    );
    const data = context.getImageData(left, top, width, height).data;
    let best = [17, 17, 20];
    let darkest = 3 * 255;
    for (let at = 0; at < data.length; at += 4) {
      const total = data[at] + data[at + 1] + data[at + 2];
      if (total < darkest) {
        darkest = total;
        best = [data[at], data[at + 1], data[at + 2]];
      }
    }
    return "#" + best.map((v) => v.toString(16).padStart(2, "0")).join("");
  }

  /**
   * Lifts a run off the page: the original words are covered and the same
   * words come back as an object that can be dragged, stretched or retyped.
   */
  function liftRun(run: Run, words: string | null) {
    const action = String(++actionCount.current);
    const box = {
      x: run.x / dimensions.w,
      y: run.y / dimensions.h,
      w: run.w / dimensions.w,
      h: run.h / dimensions.h,
    };
    const added: Mark[] = [
      {
        page,
        ...box,
        type: "replace",
        text: "",
        size: 10,
        color: "#111114",
        background: behind(run),
        action,
        sourceRun: run,
        original: run.text,
      },
    ];
    if (words !== null)
      added.push({
        page,
        ...box,
        type: "text",
        text: words,
        size: run.size,
        color: ink(run),
        action,
      });
    (hiddenRuns.current[page] ??= new Set()).add(runKey(run));
    setUndone([]);
    setMarks((previous) => {
      setSelected(words !== null ? previous.length + 1 : -1);
      return [...previous, ...added];
    });
    setRuns((previous) => previous.filter((item) => item !== run));
    setEditing(undefined);
  }

  function sameColumn(a: Run, b: Run) {
    const overlap = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
    const narrower = Math.max(1, Math.min(a.w, b.w));
    const left = Math.abs(a.x - b.x) < 10;
    const right = Math.abs(a.x + a.w - (b.x + b.w)) < 10;
    const center = Math.abs(a.x + a.w / 2 - (b.x + b.w / 2)) < 12;
    return overlap > narrower * 0.45 || left || right || center;
  }
  function paragraphAlign(group: Run[]) {
    if (group.length < 2) return "left";
    const spread = (values: number[]) => Math.max(...values) - Math.min(...values);
    const left = spread(group.map((item) => item.x));
    const right = spread(group.map((item) => item.x + item.w));
    const center = spread(group.map((item) => item.x + item.w / 2));
    if (right < 8 && left > 8) return "right";
    if (center < 8 && left > 8) return "center";
    if (left < 8 && right < 8 && group.length > 2) return "justify";
    return "left";
  }
  function paragraphOf(run: Run) {
    const ordered = [...runs].sort((a, b) => a.y - b.y || a.x - b.x);
    const group = [run];
    let changed = true;
    while (changed) {
      changed = false;
      for (const item of ordered) {
        if (group.includes(item)) continue;
        const near = group.some((member) => {
          const gap = Math.abs(member.y - item.y);
          const sameLine = gap < Math.max(member.h, item.h) * 0.45;
          return (
            !sameLine &&
            sameColumn(member, item) &&
            Math.abs(member.size - item.size) < 0.8 &&
            gap < Math.max(member.h, item.h) * 1.85
          );
        });
        if (near) {
          group.push(item);
          changed = true;
        }
      }
    }
    return group.sort((a, b) => a.y - b.y || a.x - b.x);
  }
  function replaceRun(run: Run, value: string, group = [run]) {
    const action = String(++actionCount.current);
    const left = Math.min(...group.map((item) => item.x));
    const top = Math.min(...group.map((item) => item.y));
    const right = Math.max(...group.map((item) => item.x + item.w));
    const bottom = Math.max(...group.map((item) => item.y + item.h));
    for (const item of group) (hiddenRuns.current[page] ??= new Set()).add(runKey(item));
    setUndone([]);
    setMarks((previous) => [
      ...previous,
      {
        page,
        type: "replace",
        x: left / dimensions.w,
        y: top / dimensions.h,
        w: (right - left) / dimensions.w,
        h: (bottom - top) / dimensions.h,
        text: value,
        size: run.size,
        color: ink(run),
        background: behind(run),
        action,
        sourceRun: run,
        sourceRuns: group,
        original: group.map((item) => item.text).join(""),
        wrap: group.length > 1 || value.includes("\n"),
        leading: run.size * 1.2,
        align: paragraphAlign(group),
      },
    ]);
    setRuns((previous) => previous.filter((item) => !group.includes(item)));
    setEditing(undefined);
  }

  /** The bitmap as it was rendered, so a lifted picture looks unchanged. */
  function crop(pic: PageImage) {
    const target = canvas.current;
    if (!target) return "";
    const sx = target.width / dimensions.w;
    const sy = target.height / dimensions.h;
    const cut = document.createElement("canvas");
    cut.width = Math.max(1, Math.round(pic.w * sx));
    cut.height = Math.max(1, Math.round(pic.h * sy));
    const context = cut.getContext("2d");
    if (!context) return "";
    context.drawImage(
      target,
      Math.round(pic.x * sx),
      Math.round(pic.y * sy),
      cut.width,
      cut.height,
      0,
      0,
      cut.width,
      cut.height,
    );
    return cut.toDataURL("image/png");
  }

  /**
   * A bitmap already inside the page cannot be moved where it lies, so its spot
   * is covered with the colour around it and the picture is drawn again as an
   * ordinary object. Passing no data simply removes it.
   */
  function liftPicture(at: number, data: string | null, moved = false) {
    const pic = pictures[at];
    if (!pic) return;
    const action = String(++actionCount.current);
    const box = {
      x: pic.x / dimensions.w,
      y: pic.y / dimensions.h,
      w: pic.w / dimensions.w,
      h: pic.h / dimensions.h,
    };
    const added: Mark[] = [
      {
        page,
        ...box,
        type: "replace",
        text: "",
        size: 10,
        color: "#111114",
        background: behind(pic),
        action,
        sourcePicture: pic,
      },
    ];
    if (data)
      added.push({
        page,
        ...box,
        type: "image",
        text: "",
        size: 12,
        color,
        data,
        action,
        moved,
        fromX: box.x,
        fromY: box.y,
        fromW: box.w,
        fromH: box.h,
      });
    (hiddenPictures.current[page] ??= new Set()).add(pictureKey(pic));
    setUndone([]);
    setMarks((previous) => {
      setSelected(data ? previous.length + 1 : -1);
      return [...previous, ...added];
    });
    setPictures((previous) => previous.filter((_, index) => index !== at));
    setPicked(-1);
  }

  /** Keeps the drag alive outside the shape, and never breaks it if it cannot. */
  function capture(e: React.PointerEvent) {
    try {
      (e.target as Element).setPointerCapture(e.pointerId);
    } catch {
      /* Some pointers are gone by the time we ask; dragging still works. */
    }
  }

  function startResize(e: React.PointerEvent, index: number, corner: string) {
    e.stopPropagation();
    const [px, py] = pagePoint(e);
    resize.current = {
      index,
      corner,
      start: marks[index],
      px,
      py,
      pointer: e.pointerId,
    };
    setSelected(index);
    capture(e);
  }

  function dragResize(e: React.PointerEvent) {
    const held = resize.current;
    if (!held || held.pointer !== e.pointerId) return;
    const [px, py] = pagePoint(e);
    const dx = px - held.px;
    const dy = py - held.py;
    const start = held.corner;
    const from = held.start;
    let { x, y, w, h } = from;
    if (start.includes("w")) {
      x = from.x + dx;
      w = from.w - dx;
    }
    if (start.includes("e")) w = from.w + dx;
    if (start.includes("n")) {
      y = from.y + dy;
      h = from.h - dy;
    }
    if (start.includes("s")) h = from.h + dy;
    const least = 0.01;
    if (w < least) {
      if (start.includes("w")) x = from.x + from.w - least;
      w = least;
    }
    if (h < least) {
      if (start.includes("n")) y = from.y + from.h - least;
      h = least;
    }
    x = Math.min(Math.max(x, 0), 1 - least);
    y = Math.min(Math.max(y, 0), 1 - least);
    w = Math.min(w, 1 - x);
    h = Math.min(h, 1 - y);
    // Words keep their proportions: a taller box means bigger letters.
    const grown = from.h > 0 ? h / from.h : 1;
    setMarks((list) =>
      list.map((item, at) =>
        at === held.index
          ? {
              ...item,
              x: Math.min(Math.max(x, 0), 1),
              y: Math.min(Math.max(y, 0), 1),
              w,
              h,
              size: ["text", "signature", "replace"].includes(item.type)
                ? Math.min(200, Math.max(4, Math.round(from.size * grown)))
                : item.size,
            }
          : item,
      ),
    );
  }

  function pagePoint(e: React.PointerEvent) {
    const matrix = overlay.current?.getScreenCTM();
    if (matrix) {
      const value = new DOMPoint(e.clientX, e.clientY).matrixTransform(
        matrix.inverse(),
      );
      return [
        Math.max(0, Math.min(1, value.x / dimensions.w)),
        Math.max(0, Math.min(1, value.y / dimensions.h)),
      ];
    }
    const r = area.current!.getBoundingClientRect();
    return [
      Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
      Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
    ];
  }
  function down(e: React.PointerEvent) {
    if (rendering || e.button !== 0) return;
    if ((mode === "text" || mode === "signature" || mode === "note" || mode === "link") && !text.trim()) {
      setError(
        t(
          "Escreve primeiro o texto ou o nome da assinatura.",
          "Enter the text or signature name first.",
        ),
      );
      return;
    }
    if (mode === "image" && !image) {
      fileInput.current?.click();
      return;
    }
    e.currentTarget.setPointerCapture(e.pointerId);
    const [x, y] = pagePoint(e);
    setError("");
    const mark: Mark = {
      page,
      type: mode,
      x,
      y,
      w: 0.25,
      h: Math.min(0.1, (size / dimensions.h) * 1.4),
      text,
      size,
      color,
      data: image,
    };
    if (mode === "draw") mark.points = [[x, y]];
    if (mode === "image") mark.h = 0.2;
    setCurrent(mark);
  }
  function move(e: React.PointerEvent) {
    if (!current) return;
    const [x, y] = pagePoint(e);
    if (current.type === "draw") {
      setCurrent({
        ...current,
        points: [...current.points!, [x, y]].slice(0, 5000),
      });
      return;
    }
    if (["text", "signature", "image"].includes(current.type)) return;
    setCurrent({
      ...current,
      w: Math.max(0.002, x - current.x),
      h: Math.max(0.002, y - current.y),
    });
  }
  function up() {
    if (current) {
      setUndone([]);
      setMarks((prev) => [...prev, current]);
      setCurrent(undefined);
    }
  }
  function undoLast() {
    setMarks((current) => {
      const last = current.at(-1);
      if (!last) return current;
      const removed = last.action
        ? current.filter((mark) => mark.action === last.action)
        : [last];
      const source = removed.find(
        (mark) => mark.sourceRun || mark.sourcePicture,
      );
      const restored = source?.sourceRuns ?? (source?.sourceRun ? [source.sourceRun] : []);
      for (const run of restored) {
        hiddenRuns.current[source!.page]?.delete(runKey(run));
      }
      if (restored.length && source?.page === page)
        setRuns((items) => [...items, ...restored]);
      if (source?.sourcePicture) {
        hiddenPictures.current[source.page]?.delete(
          pictureKey(source.sourcePicture),
        );
        if (source.page === page)
          setPictures((items) => [...items, source.sourcePicture!]);
      }
      setUndone((stack) => [...stack, removed]);
      return last.action
        ? current.filter((mark) => mark.action !== last.action)
        : current.slice(0, -1);
    });
    setSelected(-1);
  }
  function redoLast() {
    const group = undone.at(-1);
    if (!group) return;
    const source = group.find((mark) => mark.sourceRun || mark.sourcePicture);
    const hidden = source?.sourceRuns ?? (source?.sourceRun ? [source.sourceRun] : []);
    if (hidden.length && source) {
      hiddenRuns.current[source.page] ??= new Set();
      for (const run of hidden) hiddenRuns.current[source.page].add(runKey(run));
      if (source.page === page)
        setRuns((items) => items.filter((run) => !hidden.some((item) => runKey(item) === runKey(run))));
    }
    if (source?.sourcePicture) {
      hiddenPictures.current[source.page] ??= new Set();
      hiddenPictures.current[source.page].add(pictureKey(source.sourcePicture));
      if (source.page === page)
        setPictures((items) =>
          items.filter((picture) => pictureKey(picture) !== pictureKey(source.sourcePicture!)),
        );
    }
    setMarks((current) => [...current, ...group]);
    setUndone((stack) => stack.slice(0, -1));
    setSelected(-1);
  }
  function savePdf() {
    if (busy) return;
    onSave({
      annotations: marks.flatMap((mark) => {
        const moved = marks.some(
          (item) => item.action === mark.action && item.moved,
        );
        if (moved && mark.type === "replace") return [];
        const { action, sourceRun, sourceRuns, sourcePicture, moved: isMoved, ...saved } = mark;
        if (isMoved)
          return [{
            ...saved,
            type: "move",
          }];
        return [saved];
      }),
      pages: order.map((n) => (n < 0 ? `b${-n}` : String(n))).join(","),
      rotations,
      password,
      find,
      replacement,
      header,
      footer,
      watermark,
      numbers,
      flatten,
    });
  }
  async function insertPdf(file: File) {
    setInserting(true);
    setError("");
    try {
      const status = await api<{ max_upload_mb: number }>("/status");
      if (file.size > status.max_upload_mb * 1024 ** 2) {
        setError(t("O ficheiro excede o limite de envio.", "The file is over the upload limit."));
        return;
      }
      const added = await api<{ index: number }>(`/jobs/${jobId}/files`, "POST", {
        name: file.name.toLowerCase().endsWith(".pdf") ? file.name : "insert.pdf",
        size: file.size,
      });
      await uploadFile(jobId, added.index, file, () => {});
      const extra = await loadPdf(`/api/jobs/${jobId}/original/${added.index}`);
      setExtraDoc(extra);
      setOrder((current) => {
        const next = [...current];
        const at = next.indexOf(page) + 1;
        next.splice(at, 0, ...Array.from({ length: extra.numPages }, (_, i) => originalPages + i + 1));
        return next;
      });
    } catch {
      setError(t("Não foi possível inserir esse PDF.", "Could not insert that PDF."));
    } finally {
      setInserting(false);
    }
  }
  useEffect(() => {
    bindSave?.(savePdf);
  });
  function insertBlank() {
    const id = -blankCount.current;
    blankCount.current += 1;
    setOrder((current) => {
      const next = [...current];
      next.splice(next.indexOf(page) + 1, 0, id);
      return next;
    });
    setPage(id);
  }
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      const typing = Boolean(
        target &&
          (target.tagName === "INPUT" ||
            target.tagName === "TEXTAREA" ||
            target.tagName === "SELECT" ||
            target.isContentEditable),
      );
      const mod = event.ctrlKey || event.metaKey;
      if (event.key === "Escape") {
        setEditing(undefined);
        setSelected(-1);
        setCurrent(undefined);
        return;
      }
      if (mod && event.key.toLowerCase() === "s") {
        event.preventDefault();
        savePdf();
        return;
      }
      if (mod && event.key.toLowerCase() === "f") {
        event.preventDefault();
        setFindOpen(true);
        window.setTimeout(() => findInput.current?.focus(), 0);
        return;
      }
      if (mod && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redoLast();
        else undoLast();
        return;
      }
      if (mod && event.key.toLowerCase() === "y") {
        event.preventDefault();
        redoLast();
        return;
      }
      if (typing) return;
      if ((event.key === "Delete" || event.key === "Backspace") && selected >= 0) {
        event.preventDefault();
        setMarks((list) => list.filter((_, at) => at !== selected));
        setSelected(-1);
        return;
      }
      const direction: Record<string, [number, number]> = {
        ArrowLeft: [-1, 0],
        ArrowRight: [1, 0],
        ArrowUp: [0, -1],
        ArrowDown: [0, 1],
      };
      const delta = direction[event.key];
      if (!delta || selected < 0) return;
      event.preventDefault();
      const amount = event.shiftKey ? 10 : 1;
      const dx = (delta[0] * amount) / Math.max(1, dimensions.w * pageScale);
      const dy = (delta[1] * amount) / Math.max(1, dimensions.h * pageScale);
      setMarks((list) =>
        list.map((item, at) =>
          at === selected
            ? {
                ...item,
                x: Math.min(Math.max(item.x + dx, 0), Math.max(0, 1 - item.w)),
                y: Math.min(Math.max(item.y + dy, 0), Math.max(0, 1 - item.h)),
              }
            : item,
        ),
      );
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  function movePage(direction: number) {
    const idx = order.indexOf(page),
      target = idx + direction;
    if (target < 0 || target >= order.length) return;
    const next = [...order];
    [next[idx], next[target]] = [next[target], next[idx]];
    setOrder(next);
  }
  const all = [
    ...marks.filter((m) => m.page === page),
    ...(current ? [current] : []),
  ];
  if (!doc)
    return (
      <div className="editor-loading">
        <p>{error || t("A abrir o documento…", "Opening document…")}</p>
        {error && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setAttempt((a) => a + 1);
            }}
          >
            <label>
              {t("Palavra-passe do PDF", "PDF password")}
              <input
                type="password"
                autoComplete="off"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button className="secondary">{t("Abrir PDF", "Open PDF")}</button>
          </form>
        )}
      </div>
    );
  return (
    <div className={"pdf-editor " + (wide ? "wide" : "") + (pageMenu ? " pages-open" : "") + (docOpen ? " doc-open" : "")}>
      {editing && (
        <div
          className="run-editor"
          role="dialog"
          aria-label={t("Editar texto", "Edit text")}
        >
          <label>
            {t("Substituir este texto", "Replace this text")}
            <input
              autoFocus
              value={editing.draft}
              maxLength={1000}
              onChange={(event) =>
                setEditing({ ...editing, draft: event.target.value })
              }
              onKeyDown={(event) => {
                if (event.key === "Enter")
                  replaceRun(editing.run, editing.draft, editing.runs);
                if (event.key === "Escape") setEditing(undefined);
              }}
            />
          </label>
          <div className="actions">
            <button
              className="secondary compact"
              onClick={() => liftRun(editing.run, null)}
            >
              <Trash2 size={14} />
              {t("Apagar", "Delete")}
            </button>
            <button
              className="secondary compact"
              onClick={() => liftRun(editing.run, editing.draft)}
            >
              <Move size={14} />
              {t("Mover ou esticar", "Move or stretch")}
            </button>
            <button
              className="secondary compact"
              onClick={() => setEditing(undefined)}
            >
              {t("Cancelar", "Cancel")}
            </button>
            <button
              className="primary compact"
              onClick={() => replaceRun(editing.run, editing.draft, editing.runs)}
            >
              {t("Trocar aqui", "Replace here")}
            </button>
          </div>
          <small>
            {t(
              "“Trocar aqui” deixa as palavras no sítio; “Mover ou esticar” solta-as para as arrastares para onde quiseres. Em ambos os casos o texto original fica tapado com a cor da página, e o tipo de letra pode não ser exatamente igual.",
              "“Replace here” keeps the words in place; “Move or stretch” frees them so you can drag them anywhere. Either way the original run is covered with the page colour, and the typeface may not match exactly.",
            )}
          </small>
        </div>
      )}
      {picked >= 0 && pictures[picked] && (
        <div className="run-editor picture-editor">
          <strong>{t("Imagem do documento", "Document image")}</strong>
          <small>
            {t(
              "A imagem é levantada da página: o sítio original fica tapado com a cor à volta e ficas com um objeto que podes arrastar, esticar ou trocar.",
              "The picture is lifted off the page: its original spot is covered with the colour around it and you get an object you can drag, stretch or swap.",
            )}
          </small>
          <div className="actions">
            <button
              className="primary"
              onClick={() => liftPicture(picked, crop(pictures[picked]), true)}
            >
              <Move size={15} />
              {t("Mover ou esticar", "Move or stretch")}
            </button>
            <button
              className="secondary"
              onClick={() => {
                swapPicture.current = picked;
                fileInput.current?.click();
              }}
            >
              <Replace size={15} />
              {t("Trocar imagem", "Swap image")}
            </button>
            <button
              className="secondary"
              onClick={() => liftPicture(picked, null)}
            >
              <Trash2 size={15} />
              {t("Remover", "Remove")}
            </button>
            <button className="link" onClick={() => setPicked(-1)}>
              {t("Cancelar", "Cancel")}
            </button>
          </div>
        </div>
      )}
      <div
        className="editor-bar"
        role="toolbar"
        aria-label={t("Ferramentas de edição", "Editing tools")}
      >
        {[
          ["edit"],
          ["text", "image", "signature", "draw", "rect"],
          ["highlight", "underline", "strike", "note", "link"],
          ["redact"],
        ].map((group) => (
          <div className="editor-group" key={group.join("-")}>
            {group.map((id) => {
              const item = modes.find((entry) => entry[0] === id);
              if (!item) return null;
              const Icon = item[1];
              return (
                <button
                  key={id}
                  type="button"
                  className={"editor-icon " + (mode === id ? "selected" : "")}
                  title={item[2]}
                  aria-label={item[2]}
                  aria-pressed={mode === id}
                  onClick={() => {
                    setMode(id);
                    if (id === "image") fileInput.current?.click();
                  }}
                >
                  <Icon size={18} />
                </button>
              );
            })}
          </div>
        ))}
        <div className="editor-group">
          <button type="button" className={"editor-icon " + (pageMenu ? "selected" : "")} title={t("Páginas", "Pages")} aria-label={t("Páginas", "Pages")} aria-pressed={pageMenu} onClick={() => setPageMenu((value) => !value)}>
            <Layers size={18} />
          </button>
        </div>
        <div className="editor-group editor-group-end">
          <button type="button" className="editor-icon" title={t("Desfazer", "Undo")} aria-label={t("Desfazer", "Undo")} disabled={!marks.length} onClick={undoLast}>
            <Undo2 size={18} />
          </button>
          <button type="button" className="editor-icon" title={t("Refazer", "Redo")} aria-label={t("Refazer", "Redo")} disabled={!undone.length} onClick={redoLast}>
            <Redo2 size={18} />
          </button>
          <button type="button" className="editor-icon" title={t("Reduzir zoom", "Zoom out")} aria-label={t("Reduzir zoom", "Zoom out")} disabled={zoom <= 0.5} onClick={() => setZoom((v) => Math.max(0.5, Math.round((v - 0.25) * 100) / 100))}>
            <ZoomOut size={18} />
          </button>
          <button type="button" className="editor-zoom" aria-label={t("Repor o zoom", "Reset zoom")} onClick={() => setZoom(1)}>
            {Math.round(zoom * 100)}%
          </button>
          <button type="button" className="editor-icon" title={t("Aumentar zoom", "Zoom in")} aria-label={t("Aumentar zoom", "Zoom in")} disabled={zoom >= 3} onClick={() => setZoom((v) => Math.min(3, Math.round((v + 0.25) * 100) / 100))}>
            <ZoomIn size={18} />
          </button>
          <button type="button" className={"editor-icon " + (findOpen ? "selected" : "")} title={t("Procurar", "Find")} aria-label={t("Procurar", "Find")} aria-pressed={findOpen} onClick={() => setFindOpen((value) => !value)}>
            <Search size={18} />
          </button>
          <button type="button" className={"editor-icon " + (docOpen ? "selected" : "")} title={t("Documento", "Document")} aria-label={t("Documento", "Document")} aria-pressed={docOpen} onClick={() => setDocOpen((value) => !value)}>
            <PanelRight size={18} />
          </button>
          <button type="button" className="editor-icon" title={wide ? t("Reduzir", "Shrink") : t("Ecrã inteiro", "Fullscreen")} aria-label={wide ? t("Reduzir", "Shrink") : t("Ecrã inteiro", "Fullscreen")} aria-pressed={wide} onClick={() => setWide((value) => !value)}>
            {wide ? <Minimize2 size={18} /> : <Maximize2 size={18} />}
          </button>
        </div>
      </div>
      {findOpen && (
        <div className="editor-find">
          <label>
            {t("Procurar", "Find")}
            <input ref={findInput} value={find} maxLength={200} onChange={(e) => setFind(e.target.value)} />
          </label>
          <label>
            {t("Substituir", "Replace")}
            <input value={replacement} maxLength={1000} onChange={(e) => setReplacement(e.target.value)} />
          </label>
        </div>
      )}
      <div className={"editor-properties editor-options" + (mode === "edit" ? " is-empty" : "")}>
        {["text", "signature", "note", "link"].includes(mode) && (
          <>
            <label>
              {mode === "signature"
                ? t("Nome da assinatura visual", "Visual signature name")
                : mode === "link"
                  ? t("Endereço https", "https address")
                  : mode === "note"
                    ? t("Texto da nota", "Note text")
                    : t("Texto a adicionar", "Text to add")}
              <input
                value={text}
                maxLength={1000}
                onChange={(e) => setText(e.target.value)}
              />
            </label>
            <label>
              {t("Tamanho", "Size")}
              <input
                type="number"
                min={6}
                max={100}
                value={size}
                onChange={(e) => setSize(+e.target.value)}
              />
            </label>
          </>
        )}
        {mode !== "edit" && (
          <label>
            {t("Cor", "Color")}
            <input
              type="color"
              value={color}
              onChange={(e) => setColor(e.target.value)}
            />
          </label>
        )}
        {(mode === "redact" || mode === "signature") && (
          <p>
            {mode === "redact"
              ? t(
                  "Arrasta uma área para remover permanentemente o conteúdo.",
                  "Drag an area to permanently remove its content.",
                )
              : t(
                  "Assinatura visual, sem certificado digital.",
                  "Visual signature, without a digital certificate.",
                )}
          </p>
        )}
      </div>
      <input
        type="file"
        ref={fileInput}
        accept="image/png,image/jpeg,image/webp"
        className="visually-hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (!f) return;
          if (f.size > 800000) {
            setError(
              t(
                "Escolhe uma imagem com menos de 800 KB.",
                "Choose an image smaller than 800 KB.",
              ),
            );
            return;
          }
          const reader = new FileReader();
          const target = swapPicture.current;
          swapPicture.current = -1;
          reader.onload = () => {
            const data = reader.result as string;
            if (target >= 0) liftPicture(target, data);
            else setImage(data);
          };
          reader.readAsDataURL(f);
          e.target.value = "";
        }}
      />
      <div className="editor-workspace">
        <aside className="page-list">
          <strong>{t("Páginas", "Pages")}</strong>
          {order.map((n, i) => (
            <button
              key={n}
              className={
                (page === n ? "selected " : "") +
                (dragPage === n ? "dragging" : "")
              }
              draggable
              onDragStart={() => setDragPage(n)}
              onDragEnd={() => setDragPage(null)}
              onDragOver={(event) => {
                event.preventDefault();
                if (dragPage === null || dragPage === n) return;
                setOrder((current) => {
                  const next = current.filter((value) => value !== dragPage);
                  next.splice(next.indexOf(n), 0, dragPage);
                  return next;
                });
              }}
              onDrop={(event) => event.preventDefault()}
              onClick={() => setPage(n)}
            >
              {n > originalPages && extraDoc ? (
                <FilePage doc={extraDoc} n={n - originalPages} />
              ) : n > 0 ? (
                <FilePage doc={doc} n={n} />
              ) : (
                <span className="blank-thumb" />
              )}
              <small>
                {i + 1}
                {rotations[String(n)] ? ` · ${rotations[String(n)]}°` : ""}
              </small>
            </button>
          ))}
          <div className="page-menu">
            <button type="button" className="secondary compact" aria-expanded={pageMenu} onClick={() => setPageMenu((value) => !value)}>
              {t("Página", "Page")}
            </button>
            {pageMenu && (
              <div className="page-menu-list">
                <button type="button" onClick={() => setRotations((r) => ({ ...r, [page]: ((r[page] || 0) + 90) % 360 }))}>
                  {t("Rodar ao guardar", "Rotate on save")} {rotations[page] || 0}°
                </button>
                <button type="button" disabled={order.indexOf(page) === 0} onClick={() => movePage(-1)}>{t("Mover página para cima", "Move page up")}</button>
                <button type="button" disabled={order.indexOf(page) === order.length - 1} onClick={() => movePage(1)}>{t("Mover página para baixo", "Move page down")}</button>
                <button type="button" disabled={order.length === 1} onClick={() => { const next = order.filter((n) => n !== page); setOrder(next); setPage(next[0]); }}>{t("Eliminar página", "Delete page")}</button>
                <button type="button" onClick={insertBlank}>{t("Inserir página", "Insert page")}</button>
                <button type="button" disabled={order.length === 1} onClick={() => setOrder([page])}>{t("Extrair esta página", "Extract this page")}</button>
                <label>
                  {inserting ? t("A inserir…", "Inserting…") : t("Inserir PDF", "Insert PDF")}
                  <input type="file" accept="application/pdf" hidden disabled={inserting || Boolean(extraDoc)} onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void insertPdf(file); }} />
                </label>
              </div>
            )}
          </div>
        </aside>
        <div className="paper-scroller">
          <div
            className="paper"
            ref={area}
            style={{
              aspectRatio: `${dimensions.w} / ${dimensions.h}`,
              width: `calc(min(100%, 650px) * ${zoom})`,
            }}
            onPointerDown={down}
            onPointerMove={move}
            onPointerUp={up}
            onPointerCancel={() => setCurrent(undefined)}
          >
            <canvas ref={canvas} />
            {live && (
              <img className="live-preview" src={live} alt="" />
            )}
            {mode === "edit" && !rendering && pictures.length > 0 && (
              <div className="picture-layer">
                {pictures.map((pic, index) => (
                  <button
                    key={index}
                    className={
                      "pdf-picture " + (picked === index ? "picked" : "")
                    }
                    title={t("Imagem do documento", "Document image")}
                    aria-label={t("Editar esta imagem", "Edit this image")}
                    style={{
                      left: (pic.x / dimensions.w) * 100 + "%",
                      top: (pic.y / dimensions.h) * 100 + "%",
                      width: (pic.w / dimensions.w) * 100 + "%",
                      height: (pic.h / dimensions.h) * 100 + "%",
                    }}
                    onPointerDown={(event) => event.stopPropagation()}
                    onClick={(event) => {
                      event.stopPropagation();
                      setPicked(index);
                    }}
                  />
                ))}
              </div>
            )}
            {mode === "edit" && !rendering && (
              <div className="text-layer">
                {runs.map((run, index) => (
                  <button
                    key={index}
                    className="text-run"
                    title={run.text}
                    style={{
                      left: (run.x / dimensions.w) * 100 + "%",
                      top: (run.y / dimensions.h) * 100 + "%",
                      width: (run.w / dimensions.w) * 100 + "%",
                      height: (run.h / dimensions.h) * 100 + "%",
                    }}
                    onPointerDown={(event) => event.stopPropagation()}
                    onClick={(event) => {
                      event.stopPropagation();
                      setEditing({
                        run,
                        draft: paragraphOf(run).map((item) => item.text).join("\n"),
                        runs: paragraphOf(run),
                      });
                    }}
                  />
                ))}
              </div>
            )}
            <svg
              ref={overlay}
              className="annotation-layer"
              viewBox={`0 0 ${dimensions.w} ${dimensions.h}`}
            >
              {all.map((m, i) => {
                const x = m.x * dimensions.w,
                  y = m.y * dimensions.h,
                  w = m.w * dimensions.w,
                  h = m.h * dimensions.h;
                if (m.type === "replace" && live)
                  return null;
                if (m.type === "replace")
                  return (
                    <g key={i}>
                      <rect
                        x={x}
                        y={y}
                        width={w}
                        height={h}
                        fill={m.background}
                      />
                      <text
                        x={x}
                        y={y + h - m.size * 0.25}
                        fill={m.color}
                        fontFamily="Helvetica, Arial, sans-serif"
                        fontSize={m.size}
                      >
                        {m.text}
                      </text>
                    </g>
                  );
                if (m.type === "text" || m.type === "signature")
                  return (
                    <text
                      key={i}
                      x={x}
                      y={y + h}
                      fill={m.color}
                      fontFamily="Helvetica, Arial, sans-serif"
                      fontSize={m.size}
                      fontStyle={m.type === "signature" ? "italic" : "normal"}
                    >
                      {m.text}
                    </text>
                  );
                if (m.type === "draw")
                  return (
                    <polyline
                      key={i}
                      points={m
                        .points!.map(
                          (p) =>
                            `${p[0] * dimensions.w},${p[1] * dimensions.h}`,
                        )
                        .join(" ")}
                      fill="none"
                      stroke={m.color}
                    />
                  );
                if (m.type === "image")
                  return (
                    <image
                      key={i}
                      x={x}
                      y={y}
                      width={w}
                      height={h}
                      href={m.data}
                      preserveAspectRatio="none"
                    />
                  );
                if (m.type === "underline")
                  return (
                    <line
                      key={i}
                      x1={x}
                      y1={y + h}
                      x2={x + w}
                      y2={y + h}
                      stroke={m.color}
                    />
                  );
                return (
                  <rect
                    key={i}
                    x={x}
                    y={y}
                    width={w}
                    height={h}
                    fill={
                      m.type === "redact"
                        ? "black"
                        : m.type === "highlight"
                          ? "#ffdb00"
                          : "none"
                    }
                    fillOpacity={m.type === "highlight" ? 0.3 : 1}
                    stroke={m.type === "rect" ? m.color : "none"}
                  />
                );
              })}
              {marks.map((m, index) => {
                if (m.page !== page || m.type === "replace") return null;
                const x = m.x * dimensions.w,
                  y = m.y * dimensions.h;
                const w = Math.max(m.w * dimensions.w, m.size || 12);
                const h = Math.max(m.h * dimensions.h, (m.size || 12) * 1.2);
                return (
                  <rect
                    key={"hit" + index}
                    className={
                      "mark-hit " + (selected === index ? "selected" : "")
                    }
                    x={x}
                    y={y}
                    width={w}
                    height={h}
                    tabIndex={0}
                    role="button"
                    aria-label={t("Objeto editável", "Editable object")}
                    onPointerDown={(event) => {
                      event.stopPropagation();
                      setSelected(index);
                      const [px, py] = pagePoint(event);
                      grab.current = {
                        index,
                        x: px - m.x,
                        y: py - m.y,
                        pointer: event.pointerId,
                      };
                      capture(event);
                    }}
                    onPointerMove={(event) => {
                      const held = grab.current;
                      if (!held || held.pointer !== event.pointerId) return;
                      const [px, py] = pagePoint(event);
                      const nx = px - held.x;
                      const ny = py - held.y;
                      setMarks((list) =>
                        list.map((item, at) =>
                          at === held.index
                            ? {
                                ...item,
                                x: Math.min(
                                  Math.max(nx, 0),
                                  Math.max(0, 1 - item.w),
                                ),
                                y: Math.min(
                                  Math.max(ny, 0),
                                  Math.max(0, 1 - item.h),
                                ),
                              }
                            : item,
                        ),
                      );
                    }}
                    onKeyDown={(event) => {
                      const direction: Record<string, [number, number]> = {
                        ArrowLeft: [-1, 0],
                        ArrowRight: [1, 0],
                        ArrowUp: [0, -1],
                        ArrowDown: [0, 1],
                      };
                      const delta = direction[event.key];
                      if (!delta) return;
                      event.preventDefault();
                      event.stopPropagation();
                      const amount = event.shiftKey ? 10 : 1;
                      const dx =
                        (delta[0] * amount) /
                        Math.max(1, dimensions.w * pageScale);
                      const dy =
                        (delta[1] * amount) /
                        Math.max(1, dimensions.h * pageScale);
                      setMarks((list) =>
                        list.map((item, at) =>
                          at === index
                            ? {
                                ...item,
                                x: Math.min(
                                  Math.max(item.x + dx, 0),
                                  Math.max(0, 1 - item.w),
                                ),
                                y: Math.min(
                                  Math.max(item.y + dy, 0),
                                  Math.max(0, 1 - item.h),
                                ),
                              }
                            : item,
                        ),
                      );
                    }}
                    onPointerUp={() => {
                      grab.current = null;
                    }}
                    onPointerCancel={() => {
                      grab.current = null;
                    }}
                  />
                );
              })}
              {selected >= 0 &&
                marks[selected] &&
                marks[selected].page === page &&
                marks[selected].type !== "draw" &&
                (() => {
                  const m = marks[selected];
                  const x = m.x * dimensions.w;
                  const y = m.y * dimensions.h;
                  const w = Math.max(m.w * dimensions.w, m.size || 12);
                  const h = Math.max(m.h * dimensions.h, (m.size || 12) * 1.2);
                  const corners: [string, number, number][] = [
                    ["nw", x, y],
                    ["ne", x + w, y],
                    ["sw", x, y + h],
                    ["se", x + w, y + h],
                  ];
                  return (
                    <g>
                      {corners.map(([corner, hx, hy]) => (
                        <rect
                          key={corner}
                          className={"mark-grip " + corner}
                          x={hx - grip / 2}
                          y={hy - grip / 2}
                          width={grip}
                          height={grip}
                          rx={grip * 0.25}
                          onPointerDown={(event) =>
                            startResize(event, selected, corner)
                          }
                          onPointerMove={dragResize}
                          onPointerUp={() => {
                            resize.current = null;
                          }}
                          onPointerCancel={() => {
                            resize.current = null;
                          }}
                        />
                      ))}
                    </g>
                  );
                })()}
            </svg>
            {rendering && (
              <div className="rendering">
                {t("A mostrar página…", "Rendering page…")}
              </div>
            )}
          </div>
        </div>
        {docOpen && (
          <aside className="editor-doc">
            <strong>{t("Documento", "Document")}</strong>
            <label>
              {t("Cabeçalho", "Header")}
              <input value={header} maxLength={120} onChange={(e) => setHeader(e.target.value)} />
            </label>
            <label>
              {t("Rodapé", "Footer")}
              <input value={footer} maxLength={120} onChange={(e) => setFooter(e.target.value)} />
            </label>
            <label>
              {t("Marca de água", "Watermark")}
              <input value={watermark} maxLength={120} onChange={(e) => setWatermark(e.target.value)} />
            </label>
            <label className="editor-check">
              <input type="checkbox" checked={numbers} onChange={(e) => setNumbers(e.target.checked)} />
              {t("Numerar páginas", "Page numbers")}
            </label>
            <label className="editor-check">
              <input type="checkbox" checked={flatten} onChange={(e) => setFlatten(e.target.checked)} />
              {t("Achatar formulário", "Flatten form")}
            </label>
          </aside>
        )}
      </div>
      {selected >= 0 && marks[selected] && (
        <div className="selection-bar">
          <span>{t("Objeto selecionado", "Object selected")}</span>
          <button
            className="link"
            onClick={() => {
              setMarks((list) => list.filter((_, at) => at !== selected));
              setSelected(-1);
            }}
          >
            <Trash2 size={15} />
            {t("Remover", "Remove")}
          </button>
          <button className="link" onClick={() => setSelected(-1)}>
            {t("Desmarcar", "Deselect")}
          </button>
        </div>
      )}
      {marks.some((m) => m.type === "redact") && (
        <p className="notice">
          {t(
            "O texto ocultado é removido do PDF. Revê o resultado antes de o partilhares.",
            "Redacted text is removed from the PDF. Review the result before sharing.",
          )}
        </p>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
function FilePage({ doc, n }: { doc: PDFDocumentProxy; n: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const target = canvas.current;
    if (!target) return;
    let disposed = false;
    let render: ReturnType<PDFPageProxy["render"]> | undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries[0]?.isIntersecting) return;
        observer.disconnect();
        void doc
          .getPage(n)
          .then((page) => {
            if (disposed || !canvas.current) return;
            const base = page.getViewport({ scale: 1 });
            const viewport = page.getViewport({
              scale: Math.min(0.22, 54 / base.width),
            });
            canvas.current.width = viewport.width;
            canvas.current.height = viewport.height;
            render = page.render({ canvas: canvas.current, viewport });
            return render.promise;
          })
          .catch(() => {});
      },
      { rootMargin: "120px" },
    );
    observer.observe(target);
    return () => {
      disposed = true;
      observer.disconnect();
      render?.cancel();
    };
  }, [doc, n]);
  return (
    <span className="page-miniature">
      <canvas ref={canvas} aria-hidden="true" />
      <span>{n}</span>
    </span>
  );
}
