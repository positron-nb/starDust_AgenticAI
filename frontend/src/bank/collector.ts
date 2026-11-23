// Behavioural telemetry collector for the mock bank.
// Collects interaction TIMING and GEOMETRY only.  It never reads key values or field contents,
// and it records nothing at all on credential fields (password / OTP).  It only starts after consent.

const SENSITIVE = new Set(["password", "otp", "pin", "cvv"]);

export type Sender = (events: any[]) => Promise<void>;

export class Collector {
  private buf: any[] = [];
  private lastMove = 0;
  private wheelAcc = 0;
  private wheelTimer: any = null;
  private downAt = new Map<string, number>();
  private flushTimer: any = null;
  page = "/login";
  private handlers: [string, any][] = [];

  constructor(private send: Sender) {}

  start() {
    const on = (t: string, h: any, opts?: any) => { window.addEventListener(t, h, opts); this.handlers.push([t, h]); };
    on("pointermove", (e: PointerEvent) => {
      if (e.pointerType === "touch") return;
      const now = Date.now();
      if (now - this.lastMove < 50) return; // throttle ~20 Hz
      this.lastMove = now;
      this.push({ event_type: "pointer_move", x: Math.round(e.clientX), y: Math.round(e.clientY) });
    }, { passive: true });
    on("click", (e: MouseEvent) => {
      const el = (e.target as HTMLElement)?.closest?.("[data-track]") as HTMLElement | null;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const keyboard = e.detail === 0; // activated via keyboard
      this.push({ event_type: "click", target: el.dataset.track, ...(keyboard ? {} : {
        x: Math.round(e.clientX), y: Math.round(e.clientY),
        dx_center: +(e.clientX - (r.left + r.width / 2)).toFixed(1), dy_center: +(e.clientY - (r.top + r.height / 2)).toFixed(1) }) });
    }, true);
    on("keydown", (e: KeyboardEvent) => {
      const f = this.field(e);
      if (f && SENSITIVE.has(f)) return;
      this.downAt.set(e.code, performance.now());
    }, true);
    on("keyup", (e: KeyboardEvent) => {
      const f = this.field(e);
      if (f && SENSITIVE.has(f)) return;
      const t0 = this.downAt.get(e.code);
      this.downAt.delete(e.code);
      const kc = e.key === "Backspace" ? "backspace" : e.key === "Enter" ? "enter" : (e.key === "Tab" || e.key.startsWith("Arrow")) ? "nav" : e.key.length === 1 ? "char" : null;
      if (!kc) return;
      this.push({ event_type: "keystroke", key_class: kc, field: f || "_nav", hold_ms: t0 ? Math.round(performance.now() - t0) : undefined });
    }, true);
    on("paste", (e: ClipboardEvent) => {
      const f = (e.target as HTMLElement)?.dataset?.track;
      if (f && SENSITIVE.has(f)) return;
      this.push({ event_type: "keystroke", key_class: "paste", field: f || "_unknown" });
    }, true);
    on("wheel", (e: WheelEvent) => {
      this.wheelAcc += Math.abs(e.deltaY);
      clearTimeout(this.wheelTimer);
      this.wheelTimer = setTimeout(() => { this.push({ event_type: "scroll", scroll_dy: Math.round(this.wheelAcc) }); this.wheelAcc = 0; }, 50);
    }, { passive: true });
    this.flushTimer = setInterval(() => this.flush(), 1500);
  }

  stop() {
    this.handlers.forEach(([t, h]) => window.removeEventListener(t, h, true as any));
    this.handlers.forEach(([t, h]) => window.removeEventListener(t, h));
    clearInterval(this.flushTimer);
  }

  private field(e: Event): string | undefined {
    return ((e.target as HTMLElement)?.dataset?.track) || undefined;
  }

  push(ev: any) {
    this.buf.push({ timestamp: Date.now(), page: this.page, ...ev });
    if (this.buf.length > 400) this.flush();
  }

  view(page: string) {
    this.page = page;
    this.push({ event_type: "page_view" });
  }

  submit(target: string, fieldsFilled: number) {
    this.push({ event_type: "form_submit", target, fields_filled: fieldsFilled });
  }

  async flush() {
    if (!this.buf.length) return;
    const out = this.buf;
    this.buf = [];
    try { await this.send(out); } catch { /* telemetry is best-effort */ }
  }
}

export function deviceInfo() {
  let id = "";
  try {
    id = localStorage.getItem("aegis_device_id") || "";
    if (!id) { id = "dev_" + crypto.getRandomValues(new Uint32Array(2)).join(""); localStorage.setItem("aegis_device_id", id); }
  } catch { id = "dev_ephemeral"; }
  return {
    device_id: id, platform: /Mobi|Android|iPhone/i.test(navigator.userAgent) ? "mobile" : "desktop",
    screen_w: window.screen.width, screen_h: window.screen.height, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    language: navigator.language, webdriver: !!(navigator as any).webdriver, touch: navigator.maxTouchPoints > 0,
  };
}
