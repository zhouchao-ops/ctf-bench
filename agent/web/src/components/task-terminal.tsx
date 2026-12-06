import { useEffect, useRef, useState } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import { Maximize, RefreshCw } from "lucide-react";
import { token } from "@/lib/api";
import { Button } from "@/components/ui/button";
import "@xterm/xterm/css/xterm.css";
import "./task-terminal.css";

export function TaskTerminal({ id }: { id: string }) {
  const container = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("连接中");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let disposed = false;
    let interactive = false;
    let finished = false;
    let frame = 0;
    setError("");
    setStatus("连接中");
    const terminal = new Terminal({
      screenReaderMode: true,
      disableStdin: true,
      cursorBlink: true,
      fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
      fontSize: 13,
      lineHeight: 1.2,
      scrollback: 20000,
      theme: {
        background: "#ffffff",
        foreground: "#273444",
        cursor: "#273444",
        selectionBackground: "#dbeafe",
        black: "#1e293b",
        red: "#b91c1c",
        green: "#15803d",
        yellow: "#a16207",
        blue: "#1d4ed8",
        magenta: "#7e22ce",
        cyan: "#0e7490",
        white: "#64748b",
        brightBlack: "#64748b",
        brightRed: "#dc2626",
        brightGreen: "#16a34a",
        brightYellow: "#ca8a04",
        brightBlue: "#2563eb",
        brightMagenta: "#9333ea",
        brightCyan: "#0891b2",
        brightWhite: "#334155",
      },
    });
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    terminal.open(container.current!);
    fit.fit();
    const socket = new WebSocket(
      `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/api/claude/tasks/${id}/terminal/ws`,
    );
    socket.binaryType = "arraybuffer";
    const send = (value: object) => {
      if (socket.readyState === WebSocket.OPEN)
        socket.send(JSON.stringify(value));
    };
    const resizeTerminal = () => {
      if (disposed || !container.current?.clientWidth) return;
      fit.fit();
      if (interactive)
        send({ type: "resize", cols: terminal.cols, rows: terminal.rows });
    };
    const resize = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(resizeTerminal);
    });
    resize.observe(container.current!);
    const input = terminal.onData((data) => {
      if (!interactive) return;
      for (let offset = 0; offset < data.length; offset += 4096)
        send({ type: "input", data: data.slice(offset, offset + 4096) });
    });
    // Legacy mouse reports contain bytes above 127; UTF-8 would corrupt coordinates.
    const binaryInput = terminal.onBinary((data) => {
      if (interactive && socket.readyState === WebSocket.OPEN)
        socket.send(Uint8Array.from(data, (char) => char.charCodeAt(0) & 255));
    });
    // xterm handles the event first. At a scroll boundary, keep it off the page.
    const containWheel = (event: WheelEvent) => {
      event.preventDefault();
      event.stopPropagation();
    };
    const surface = container.current!;
    surface.addEventListener("wheel", containWheel, { passive: false });
    socket.onopen = () =>
      send({
        type: "auth",
        token: token.get(),
        cols: terminal.cols,
        rows: terminal.rows,
      });
    socket.onmessage = (event) => {
      if (disposed) return;
      if (event.data instanceof ArrayBuffer) {
        terminal.write(new Uint8Array(event.data));
        return;
      }
      const message = JSON.parse(event.data);
      if (message.type === "state") {
        setStatus(message.mode === "terminal" ? "连接中" : "历史输出");
        if (message.status !== "queued" && message.status !== "running")
          terminal.resize(message.cols, message.rows);
      } else if (message.type === "ready") {
        interactive = message.interactive;
        terminal.options.disableStdin = !interactive;
        setStatus(
          interactive
            ? "已连接"
            : message.status === "queued"
              ? "排队中"
              : "启动中",
        );
        if (interactive) {
          resizeTerminal();
          terminal.focus();
        }
      } else if (message.type === "done") {
        finished = true;
        interactive = false;
        terminal.options.disableStdin = true;
        setStatus("已结束");
      }
    };
    socket.onerror = () => {
      if (!disposed) setError("终端连接失败");
    };
    socket.onclose = (event) => {
      interactive = false;
      if (!disposed) {
        terminal.options.disableStdin = true;
        if (!finished) {
          setStatus("连接中断");
          setError(event.reason || "终端连接中断");
        }
      }
    };
    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      socket.close();
      input.dispose();
      binaryInput.dispose();
      surface.removeEventListener("wheel", containWheel);
      resize.disconnect();
      terminal.dispose();
    };
  }, [id, attempt]);
  return (
    <div
      ref={panel}
      role="region"
      aria-label="任务终端"
      className="terminal-panel flex min-w-0 flex-col gap-3 rounded-xl bg-white p-3 shadow-xs sm:p-5"
    >
      <div className="flex items-center justify-between gap-3 text-xs text-muted-foreground">
        <span>{status}</span>
        <div className="flex gap-1">
          <Button
            aria-label="重新连接终端"
            variant="ghost"
            size="sm"
            onClick={() => setAttempt((x) => x + 1)}
          >
            <RefreshCw className="size-3.5" />
            重新连接
          </Button>
          <Button
            aria-label="终端全屏"
            variant="ghost"
            size="sm"
            onClick={async () => {
              try {
                if (document.fullscreenElement) await document.exitFullscreen();
                else await panel.current?.requestFullscreen();
              } catch {
                setError("浏览器不支持全屏");
              }
            }}
          >
            <Maximize className="size-3.5" />
            全屏
          </Button>
        </div>
      </div>
      <div ref={container} className="task-terminal min-w-0 flex-1" />
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}
