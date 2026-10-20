import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Highlight } from "./Highlight";

describe("Highlight 高亮安全渲染（TC-P1-17）", () => {
  it("<em>x</em> 渲染为 em 元素，其余为纯文本", () => {
    render(<Highlight text={"Agent <em>框架</em> 2.0"} />);
    const em = screen.getByText("框架");
    expect(em.tagName).toBe("EM");
    expect(screen.getByText("Agent", { exact: false })).toBeInTheDocument();
  });

  it("含 <script> 的串整体文本化，不产生脚本节点", () => {
    render(<Highlight text={"<script>alert(1)</script>正常<em>词</em>"} />);
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByText(/alert\(1\)/)).toBeInTheDocument();
    expect(screen.getByText("词").tagName).toBe("EM");
  });

  it("无高亮标记的串原样渲染", () => {
    render(<Highlight text={"普通标题"} />);
    expect(screen.getByText("普通标题")).toBeInTheDocument();
  });
});
