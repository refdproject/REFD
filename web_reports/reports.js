'use strict';
const reference = JSON.parse(document.querySelector('#reference').textContent);
const input = document.querySelector('#csv');
const generate = document.querySelector('#generate');
const statusLine = document.querySelector('#status');
const downloads = document.querySelector('#downloads');
const separate = document.querySelector('#separate');
const combined = document.querySelector('#combined');
const pageIndex = Uint8Array.from(atob(reference.index), ch => ch.charCodeAt(0));
function clearDownloads() {
  for (const link of [separate, combined]) {
    if (link.hasAttribute('href')) URL.revokeObjectURL(link.href);
    link.removeAttribute('href');
  }
  downloads.hidden = true;
}
input.addEventListener('change', () => {
  clearDownloads();
  statusLine.textContent = '';
  generate.disabled = !input.files.length;
});

function parseCSV(text) {
  const records = [];
  let fields = [], value = '', quoted = false;
  text = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === '"') {
      if (quoted && text[i + 1] === '"') { value += '"'; i++; }
      else quoted = !quoted;
    } else if (ch === ',' && !quoted) { fields.push(value); value = ''; }
    else if (ch === '\n' && !quoted) {
      fields.push(value);
      if (fields.length > 1 || fields[0].trim()) records.push(fields);
      fields = []; value = '';
    } else value += ch;
  }
  if (quoted) throw new Error('The CSV contains an unclosed quoted field.');
  if (fields.length || value.trim()) records.push([...fields, value]);
  return records;
}
function selectTemplatePages(csv) {
  const [head, ...rows] = parseCSV(csv);
  const indices = reference.features.map(f => head ? head.indexOf(f) : -1);
  if (indices.includes(-1) || rows.length !== 60)
    throw new Error('Choose the project CSV with 60 responses and all seven survey columns.');
  return rows.map((row, idx) => {
    let key = 0;
    reference.choices.forEach((choices, i) => {
      let answer = (row[indices[i]] || '').trim().toLowerCase();
      if (i === 0 && answer === 'never_save') answer = 'never';
      const choice = choices.indexOf(answer);
      if (choice < 0) throw new Error('Check the answers for participant ' + (idx + 1) + '.');
      key = key * choices.length + choice;
    });
    return pageIndex[key];
  });
}
async function buildReports(pageNumbers) {
  const library = PDFLib.PDFDocument;
  const templates = await library.load(reference.templates);
  const labels = await library.load(reference.labels);
  const merged = await library.create();
  merged.setTitle('REFD | 60 participant reports');
  const zip = new JSZip(), embedded = new Map();
  for (const [i, index] of pageNumbers.entries()) {
    const template = templates.getPage(index), stamp = labels.getPage(i);
    const size = [template.getWidth(), template.getHeight()];
    const single = await library.create();
    const page = single.addPage(size);
    page.drawPage(await single.embedPage(template));
    page.drawPage(await single.embedPage(stamp));
    zip.file('Participants/REFD-' + String(i + 1).padStart(2, '0') + '.pdf', await single.save());
    if (!embedded.has(index)) embedded.set(index, await merged.embedPage(template));
    const next = merged.addPage(size);
    next.drawPage(embedded.get(index));
    next.drawPage(await merged.embedPage(stamp));
    if ((i + 1) % 5 === 0) {
      statusLine.textContent = 'Preparing report ' + (i + 1) + ' of 60…';
      await new Promise(resolve => setTimeout(resolve, 0));
    }
  }
  const archive = await zip.generateAsync({type:'blob',compression:'DEFLATE'});
  const pdf = new Blob([await merged.save()], {type:'application/pdf'});
  separate.href = URL.createObjectURL(archive);
  combined.href = URL.createObjectURL(pdf);
  downloads.hidden = false;
}
generate.addEventListener('click', async () => {
  clearDownloads(); generate.disabled = true; input.disabled = true;
  try {
    const file = input.files[0];
    if (!file || file.size > 100000) throw new Error('Choose the project CSV with 60 responses.');
    const pages = selectTemplatePages(await file.text());
    await buildReports(pages);
    statusLine.textContent = '60 reports ready.';
  } catch (e) {
    clearDownloads(); statusLine.textContent = e.message || 'Could not prepare reports.';
  } finally { input.disabled = false; generate.disabled = !input.files.length; }
});
