// Hàm dựng tài liệu Word dùng chung (docx-js). Font Times New Roman 13, lề trái 3 cm theo quy định trình bày đồ án.
const fs = require("fs");
const {
  Paragraph, TextRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell, WidthType, ShadingType,
  BorderStyle, ImageRun, PageBreak, LevelFormat, TableOfContents,
} = require("docx");

const FONT = "Times New Roman";
const PAGE_W = 11906, MARGIN_L = 1701, MARGIN_R = 1134;   // A4, lề trái 3 cm, phải 2 cm
const TEXT_W = PAGE_W - MARGIN_L - MARGIN_R;              // 9071 DXA
const counters = { fig: 0, tab: 0, chapter: 0 };

const styles = {
  default: { document: { run: { font: FONT, size: 26 }, paragraph: { spacing: { line: 312, after: 100 } } } },
  paragraphStyles: [
    { id: "Title", name: "Title", basedOn: "Normal", run: { font: FONT, size: 32, bold: true },
      paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 0, after: 120 }, keepNext: true } },
    { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { font: FONT, size: 30, bold: true }, paragraph: { spacing: { before: 240, after: 200 }, keepNext: true, outlineLevel: 0, alignment: AlignmentType.CENTER } },
    { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { font: FONT, size: 27, bold: true }, paragraph: { spacing: { before: 200, after: 100 }, keepNext: true, outlineLevel: 1 } },
    { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
      run: { font: FONT, size: 26, bold: true, italics: true }, paragraph: { spacing: { before: 160, after: 80 }, keepNext: true, outlineLevel: 2 } },
    { id: "Caption", name: "Caption", basedOn: "Normal", run: { font: FONT, size: 24, italics: true },
      paragraph: { alignment: AlignmentType.CENTER, spacing: { before: 60, after: 160 } } },
  ],
};

const numbering = {
  config: [
    { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "–", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 567, hanging: 284 } } } }] },
    { reference: "numbers", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 567, hanging: 284 } } } }] },
  ],
};

// **đậm** và *nghiêng* trong chuỗi
function runs(s, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let last = 0, m;
  while ((m = re.exec(s))) {
    if (m.index > last) out.push(new TextRun({ text: s.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    else out.push(new TextRun({ text: t.slice(1, -1), italics: true, ...base }));
    last = m.index + t.length;
  }
  if (last < s.length) out.push(new TextRun({ text: s.slice(last), ...base }));
  return out;
}

const P = (s, opt = {}) => new Paragraph({ children: runs(s), alignment: AlignmentType.JUSTIFIED,
  indent: opt.noIndent ? undefined : { firstLine: 567 }, ...opt.p });
const PC = (s, opt = {}) => new Paragraph({ children: runs(s, opt.run || {}), alignment: AlignmentType.CENTER, spacing: opt.spacing });
const B = (s) => new Paragraph({ children: runs(s), numbering: { reference: "bullets", level: 0 }, alignment: AlignmentType.JUSTIFIED });
const N = (s, instance) => new Paragraph({ children: runs(s), numbering: { reference: "numbers", level: 0, instance: instance || 1 }, alignment: AlignmentType.JUSTIFIED });
const EQ = (s) => new Paragraph({ children: [new TextRun({ text: s, italics: true, font: "Cambria Math" })],
  alignment: AlignmentType.CENTER, spacing: { before: 80, after: 120 } });
const BR = () => new Paragraph({ children: [new PageBreak()] });

function H1(s) {
  counters.chapter += 1;
  return [new Paragraph({ children: [new PageBreak()] }),
    new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text: s })] })];
}
const H1plain = (s) => [new Paragraph({ children: [new PageBreak()] }), new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(s)] })];
const H2 = (s) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(s)] });
const H3 = (s) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(s)] });

function pngSize(path) {
  const b = fs.readFileSync(path);
  if (b[0] === 0x89) return { w: b.readUInt32BE(16), h: b.readUInt32BE(20), type: "png", data: b };
  // JPEG: tìm khung SOF
  let i = 2;
  while (i < b.length) {
    const marker = b[i + 1], len = b.readUInt16BE(i + 2);
    if (marker >= 0xc0 && marker <= 0xc3) return { h: b.readUInt16BE(i + 5), w: b.readUInt16BE(i + 7), type: "jpg", data: b };
    i += 2 + len;
  }
  throw new Error("không đọc được kích thước ảnh " + path);
}

// Ảnh + chú thích "Hình c.n"; widthCm mặc định vừa khổ chữ
function FIG(path, caption, widthCm = 15.5) {
  const img = pngSize(path);
  const wpx = widthCm / 2.54 * 96, hpx = wpx * img.h / img.w;
  counters.fig += 1;
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 40 },
      children: [new ImageRun({ type: img.type, data: img.data, transformation: { width: Math.round(wpx), height: Math.round(hpx) },
        altText: { title: caption, description: caption, name: "hinh" + counters.fig } })] }),
    new Paragraph({ style: "Caption", children: [new TextRun(`Hình ${counters.chapter}.${counters.fig}. ${caption}`)] }),
  ];
}

const border = { style: BorderStyle.SINGLE, size: 4, color: "8C8C8C" };
const borders = { top: border, bottom: border, left: border, right: border };

// Bảng có tiêu đề (hàng đầu lặp lại khi sang trang); widths theo tỉ lệ, quy đổi ra DXA
function TABLE(caption, header, rows, ratios, opt = {}) {
  counters.tab += 1;
  const total = ratios.reduce((a, b) => a + b, 0);
  const widths = ratios.map(r => Math.floor(TEXT_W * r / total));
  widths[widths.length - 1] += TEXT_W - widths.reduce((a, b) => a + b, 0);
  const align = opt.align || [];
  const cell = (txt, i, head) => new TableCell({
    borders, width: { size: widths[i], type: WidthType.DXA },
    shading: head ? { fill: "E8EEE9", type: ShadingType.CLEAR, color: "auto" } : undefined,
    margins: { top: 50, bottom: 50, left: 90, right: 90 },
    children: [new Paragraph({ spacing: { after: 0, line: 276 }, alignment: head ? AlignmentType.CENTER : (align[i] === "r" ? AlignmentType.RIGHT : (align[i] === "c" ? AlignmentType.CENTER : AlignmentType.LEFT)),
      children: runs(String(txt), { size: opt.size || 23, bold: head ? true : undefined }) })],
  });
  return [
    new Paragraph({ style: "Caption", keepNext: true, spacing: { before: 160, after: 80 },
      children: [new TextRun({ text: `Bảng ${counters.chapter}.${counters.tab}. ${caption}`, italics: false, bold: true })] }),
    new Table({ width: { size: TEXT_W, type: WidthType.DXA }, columnWidths: widths,
      rows: [new TableRow({ tableHeader: true, cantSplit: true, children: header.map((h, i) => cell(h, i, true)) }),
        ...rows.map(r => new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, i, false)) }))] }),
    new Paragraph({ spacing: { after: 60 }, children: [] }),
  ];
}

function resetChapterCounters() { counters.fig = 0; counters.tab = 0; }
const TOC = () => new TableOfContents("Mục lục", { hyperlink: true, headingStyleRange: "1-3" });

module.exports = { styles, numbering, runs, P, PC, B, N, EQ, BR, H1, H1plain, H2, H3, FIG, TABLE, TOC, counters,
  resetChapterCounters, TEXT_W, PAGE_W, MARGIN_L, MARGIN_R, FONT };
