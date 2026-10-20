/** 搜索高亮分段渲染：按 <em></em> 切分，em 内文案渲染成 chip 样式；
 *  其余文本走 React 天然转义——不引 dangerouslySetInnerHTML（TC-P1-17）。 */
import { Fragment } from "react";

type Seg = { text: string; em: boolean };

function segment(text: string): Seg[] {
  const segs: Seg[] = [];
  let em = false;
  for (const part of text.split(/(<\/?em>)/g)) {
    if (part === "<em>") em = true;
    else if (part === "</em>") em = false;
    else if (part) segs.push({ text: part, em });
  }
  return segs;
}

export function Highlight({ text }: { text: string }) {
  return (
    <>
      {segment(text).map((s, i) =>
        s.em ? <em key={i}>{s.text}</em> : <Fragment key={i}>{s.text}</Fragment>,
      )}
    </>
  );
}
