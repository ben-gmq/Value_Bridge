import { toPng } from 'html-to-image';

const LEAVE_OUT = ['react-flow__controls', 'react-flow__minimap', 'react-flow__attribution'];

export const IMAGE_FORMATS = ['png'];

export async function saveCanvasImage(el, format, fileName) {
  const canvas = el.querySelector('[data-canvas-kind]') ?? el;
  const options = {
    backgroundColor: getComputedStyle(canvas).backgroundColor,
    filter: (n) => !(n.classList && LEAVE_OUT.some((c) => n.classList.contains(c))),
    pixelRatio: 2,
  };
  if (!IMAGE_FORMATS.includes(format)) throw new Error(`unsupported format ${format}`);
  const url = await toPng(el, options);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${fileName}.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}
