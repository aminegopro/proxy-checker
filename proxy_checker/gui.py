from __future__ import annotations

import asyncio
import csv
import json
import logging
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import (
    DISABLED,
    END,
    HORIZONTAL,
    NORMAL,
    VERTICAL,
    BooleanVar,
    IntVar,
    StringVar,
    ttk,
)
from tkinter import filedialog as filedialog
from tkinter import messagebox as messagebox

from proxy_checker.checker import check_single_proxy
from proxy_checker.config import NetworkConfig, TestConfig
from proxy_checker.models import CheckResult, Proxy, ProxyStatus
from proxy_checker.output import sort_results
from proxy_checker.parser import parse_proxy_line


class ProxyCheckerGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Proxy Checker")
        self.root.geometry("1200x800")
        self.root.minsize(900, 600)

        self._running = False
        self._stop_requested = False
        self._proxies: list[Proxy] = []
        self._results: list[CheckResult] = []
        self._result_queue: queue.Queue[CheckResult] = queue.Queue()

        self._build_ui()
        self._poll_results()

    def _build_ui(self) -> None:
        self._build_menu()

        main_paned = ttk.PanedWindow(self.root, orient=HORIZONTAL)
        main_paned.pack(fill="both", expand=True, padx=5, pady=5)

        left_frame = ttk.Frame(main_paned, width=450)
        right_frame = ttk.Frame(main_paned, width=700)
        main_paned.add(left_frame, weight=1)
        main_paned.add(right_frame, weight=2)

        self._build_input_section(left_frame)
        self._build_config_section(left_frame)
        self._build_control_section(left_frame)
        self._build_stats_section(left_frame)
        self._build_results_section(right_frame)
        self._build_output_section(right_frame)

    def _build_menu(self) -> None:
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open Proxy List...", command=self._open_proxy_file)
        file_menu.add_command(label="Load Config...", command=self._load_config)
        file_menu.add_command(label="Save Config As...", command=self._save_config)
        file_menu.add_separator()
        file_menu.add_command(label="Save Alive Proxies...", command=self._save_alive_proxies)
        file_menu.add_command(label="Export JSON...", command=self._export_json)
        file_menu.add_command(label="Export CSV...", command=self._export_csv)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.quit)
        menubar.add_cascade(label="File", menu=file_menu)
        self.root.config(menu=menubar)

    def _build_input_section(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Proxy Input", padding=5)
        frame.pack(fill="x", pady=(0, 5))

        file_frame = ttk.Frame(frame)
        file_frame.pack(fill="x")
        self._proxy_file_var = StringVar(value="./proxies.txt")
        ttk.Entry(file_frame, textvariable=self._proxy_file_var).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(file_frame, text="Browse", command=self._browse_proxy_file).pack(
            side="left", padx=(5, 0)
        )
        ttk.Button(file_frame, text="Load", command=self._load_proxy_file).pack(
            side="left", padx=(2, 0)
        )

        ttk.Label(frame, text="Or paste proxies below (one per line):").pack(
            anchor="w", pady=(5, 2)
        )
        text_frame = ttk.Frame(frame)
        text_frame.pack(fill="both", expand=True)
        self._proxy_text = tk.Text(text_frame, height=6, width=50)
        proxy_scroll = ttk.Scrollbar(text_frame, command=self._proxy_text.yview)
        self._proxy_text.configure(yscrollcommand=proxy_scroll.set)
        self._proxy_text.pack(side="left", fill="both", expand=True)
        proxy_scroll.pack(side="right", fill="y")

    def _build_config_section(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Check Settings", padding=5)
        frame.pack(fill="x", pady=(0, 5))

        defaults = NetworkConfig()
        self._timeout_var = IntVar(value=defaults.timeout_ms)
        self._connect_timeout_var = IntVar(value=defaults.connect_timeout_ms)
        self._retries_var = IntVar(value=defaults.retries)
        self._concurrency_var = IntVar(value=defaults.concurrency)

        grid = ttk.Frame(frame)
        grid.pack(fill="x")

        for i, (label_text, var) in enumerate(
            [
                ("Timeout (ms):", self._timeout_var),
                ("Connect Timeout (ms):", self._connect_timeout_var),
                ("Retries:", self._retries_var),
                ("Concurrency:", self._concurrency_var),
            ]
        ):
            ttk.Label(grid, text=label_text, width=22, anchor="w").grid(
                row=i, column=0, sticky="w", pady=1
            )
            ttk.Spinbox(grid, textvariable=var, from_=1, to=9999, width=8).grid(
                row=i, column=1, sticky="w"
            )

        ttk.Separator(frame, orient=HORIZONTAL).pack(fill="x", pady=5)

        self._judge_url_var = StringVar(value="https://httpbin.org/ip")
        url_frame = ttk.Frame(frame)
        url_frame.pack(fill="x")
        ttk.Label(url_frame, text="Judge URL:").pack(side="left")
        ttk.Entry(url_frame, textvariable=self._judge_url_var).pack(
            side="left", fill="x", expand=True, padx=(5, 0)
        )

        proto_frame = ttk.Frame(frame)
        proto_frame.pack(fill="x", pady=(5, 0))
        ttk.Label(proto_frame, text="Protocols:").pack(side="left")
        self._proto_http = BooleanVar(value=True)
        self._proto_https = BooleanVar(value=True)
        self._proto_socks5 = BooleanVar(value=False)
        ttk.Checkbutton(proto_frame, text="HTTP", variable=self._proto_http).pack(
            side="left", padx=(5, 0)
        )
        ttk.Checkbutton(proto_frame, text="HTTPS", variable=self._proto_https).pack(
            side="left", padx=(5, 0)
        )
        ttk.Checkbutton(proto_frame, text="SOCKS5", variable=self._proto_socks5).pack(
            side="left", padx=(5, 0)
        )

    def _build_control_section(self, parent: ttk.Frame) -> None:
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=(5, 5))

        self._start_btn = ttk.Button(frame, text="Start Check", command=self._start_check)
        self._start_btn.pack(side="left")

        self._stop_btn = ttk.Button(frame, text="Stop", command=self._stop_check, state=DISABLED)
        self._stop_btn.pack(side="left", padx=(5, 0))

        self._progress_var = IntVar(value=0)
        self._progress_bar = ttk.Progressbar(
            frame, variable=self._progress_var, mode="determinate", length=200
        )
        self._progress_bar.pack(side="left", padx=(10, 0))

        self._progress_label = ttk.Label(frame, text="0 / 0")
        self._progress_label.pack(side="left", padx=(5, 0))

    def _build_stats_section(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Live Stats", padding=5)
        frame.pack(fill="x")

        stats_grid = ttk.Frame(frame)
        stats_grid.pack(fill="x")

        self._alive_label = ttk.Label(stats_grid, text="Alive: 0", foreground="green")
        self._alive_label.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._dead_label = ttk.Label(stats_grid, text="Dead: 0", foreground="red")
        self._dead_label.grid(row=0, column=1, sticky="w", padx=(0, 10))
        self._timeout_label = ttk.Label(stats_grid, text="Timeout: 0", foreground="orange")
        self._timeout_label.grid(row=0, column=2, sticky="w", padx=(0, 10))
        self._median_label = ttk.Label(stats_grid, text="Median: -")
        self._median_label.grid(row=0, column=3, sticky="w")

    def _build_results_section(self, parent: ttk.Frame) -> None:
        frame = ttk.LabelFrame(parent, text="Results", padding=5)
        frame.pack(fill="both", expand=True)

        columns = ("proxy", "protocol", "status", "latency", "connect", "error")
        self._tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")

        col_config = {
            "proxy": ("Proxy", 200),
            "protocol": ("Proto", 60),
            "status": ("Status", 70),
            "latency": ("Latency (ms)", 90),
            "connect": ("Connect (ms)", 90),
            "error": ("Error", 150),
        }
        for col, (heading, width) in col_config.items():
            self._tree.heading(col, text=heading, command=lambda c=col: self._sort_tree(c))  # type: ignore[misc]
            self._tree.column(col, width=width, minwidth=50)

        tree_scroll_y = ttk.Scrollbar(frame, orient=VERTICAL, command=self._tree.yview)
        tree_scroll_x = ttk.Scrollbar(frame, orient=HORIZONTAL, command=self._tree.xview)
        self._tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)

        self._tree.pack(side="left", fill="both", expand=True)
        tree_scroll_y.pack(side="right", fill="y")
        tree_scroll_x.pack(side="bottom", fill="x")

        self._tree.tag_configure("alive", foreground="green")
        self._tree.tag_configure("dead", foreground="red")
        self._tree.tag_configure("timeout", foreground="orange")

    def _build_output_section(self, parent: ttk.Frame) -> None:
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=(5, 0))

        ttk.Label(frame, text="Output:").pack(side="left")
        self._output_path_var = StringVar(value="./results")
        ttk.Entry(frame, textvariable=self._output_path_var, width=20).pack(
            side="left", padx=(5, 0)
        )
        ttk.Button(frame, text="Browse", command=self._browse_output).pack(side="left", padx=(2, 0))
        ttk.Button(frame, text="Save Working Proxies", command=self._save_alive_proxies).pack(
            side="bottom", anchor="e", pady=(5, 0)
        )

    def _open_proxy_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Open Proxy List",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self._proxy_file_var.set(path)
            self._load_proxy_file()

    def _browse_proxy_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Open Proxy List",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self._proxy_file_var.set(path)

    def _load_proxy_file(self) -> None:
        path = self._proxy_file_var.get()
        try:
            content = Path(path).read_text(encoding="utf-8")
            self._proxy_text.delete("1.0", END)
            self._proxy_text.insert("1.0", content)
        except FileNotFoundError:
            messagebox.showerror("Error", f"File not found: {path}")
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    def _browse_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Output File Base",
            filetypes=[("All files", "*.*")],
        )
        if path:
            self._output_path_var.set(path)

    def _load_config(self) -> None:
        path = filedialog.askopenfilename(
            title="Load Config", filetypes=[("YAML files", "*.yaml *.yml"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            from proxy_checker.config import load_config

            cfg = load_config(path)
            self._proxy_file_var.set(cfg.input.proxy_file)
            self._timeout_var.set(cfg.network.timeout_ms)
            self._connect_timeout_var.set(cfg.network.connect_timeout_ms)
            self._retries_var.set(cfg.network.retries)
            self._concurrency_var.set(cfg.network.concurrency)
            self._judge_url_var.set(cfg.test.judge_url)
            self._proto_http.set("http" in cfg.test.protocols)
            self._proto_https.set("https" in cfg.test.protocols)
            self._proto_socks5.set("socks5" in cfg.test.protocols)
            if cfg.output.alive_file:
                self._output_path_var.set(cfg.output.alive_file)
            messagebox.showinfo("Success", f"Config loaded from {path}")
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    def _save_config(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Save Config", filetypes=[("YAML files", "*.yaml")], defaultextension=".yaml"
        )
        if not path:
            return
        try:
            import yaml

            data = {
                "input": {"proxy_file": self._proxy_file_var.get()},
                "network": {
                    "timeout_ms": self._timeout_var.get(),
                    "connect_timeout_ms": self._connect_timeout_var.get(),
                    "retries": self._retries_var.get(),
                    "concurrency": self._concurrency_var.get(),
                },
                "test": {
                    "judge_url": self._judge_url_var.get(),
                    "protocols": self._get_protocols(),
                },
            }
            with open(path, "w") as f:
                yaml.dump(data, f)
            messagebox.showinfo("Success", f"Config saved to {path}")
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    def _get_protocols(self) -> list[str]:
        protos = []
        if self._proto_http.get():
            protos.append("http")
        if self._proto_https.get():
            protos.append("https")
        if self._proto_socks5.get():
            protos.append("socks5")
        return protos or ["http"]

    def _get_text_proxies(self) -> list[str]:
        text = self._proxy_text.get("1.0", END).strip()
        return [line for line in text.splitlines() if line.strip()]

    def _parse_all_proxies(self) -> list[Proxy]:
        proxies: list[Proxy] = []
        errors: list[str] = []
        for idx, line in enumerate(self._get_text_proxies(), start=1):
            try:
                proxy = parse_proxy_line(line, idx)
                if proxy is not None:
                    proxies.append(proxy)
            except ValueError as exc:
                errors.append(str(exc))
        if errors and not proxies:
            raise ValueError("\n".join(errors[:5]))
        return proxies

    def _start_check(self) -> None:
        if self._running:
            return

        try:
            raw_proxies = self._parse_all_proxies()
        except ValueError as exc:
            messagebox.showerror("Parse Error", str(exc))
            return

        if not raw_proxies:
            messagebox.showwarning("No Proxies", "No valid proxies to check.")
            return

        protocols = self._get_protocols()
        from proxy_checker.parser import expand_proxies

        self._proxies = expand_proxies(raw_proxies, protocols)

        self._running = True
        self._stop_requested = False
        self._results = []
        self._result_queue = queue.Queue()

        for item in self._tree.get_children():
            self._tree.delete(item)

        self._progress_var.set(0)
        self._progress_bar.configure(maximum=len(self._proxies))
        self._progress_label.configure(text=f"0 / {len(self._proxies)}")
        self._update_stats(0, 0, 0)

        self._start_btn.configure(state=DISABLED)
        self._stop_btn.configure(state=NORMAL)

        self._check_thread = threading.Thread(target=self._run_checks_thread, daemon=True)
        self._check_thread.start()

    def _stop_check(self) -> None:
        self._stop_requested = True
        self._stop_btn.configure(state=DISABLED)

    def _run_checks_thread(self) -> None:
        network = NetworkConfig(
            timeout_ms=self._timeout_var.get(),
            connect_timeout_ms=self._connect_timeout_var.get(),
            retries=self._retries_var.get(),
            concurrency=self._concurrency_var.get(),
        )
        test_cfg = TestConfig(
            judge_url=self._judge_url_var.get(),
            protocols=self._get_protocols(),
        )

        asyncio.run(self._async_checker(network, test_cfg))

    async def _async_checker(self, network: NetworkConfig, test_cfg: TestConfig) -> None:
        semaphore = asyncio.Semaphore(network.concurrency)
        pending = set()
        completed_count = 0
        total = len(self._proxies)
        proxy_iter = iter(self._proxies)

        def add_tasks(n: int) -> None:
            for _ in range(n):
                try:
                    proxy = next(proxy_iter)
                except StopIteration:
                    return
                task = asyncio.create_task(check_single_proxy(proxy, network, test_cfg, semaphore))
                pending.add(task)

        add_tasks(min(network.concurrency * 2, total))

        while pending and not self._stop_requested:
            done, pending = await asyncio.wait(
                pending, return_when=asyncio.FIRST_COMPLETED, timeout=0.1
            )
            for task in done:
                try:
                    result = task.result()
                except Exception:
                    continue
                self._result_queue.put(result)
                completed_count += 1

            if not self._stop_requested:
                add_tasks(
                    min(
                        network.concurrency * 2 - len(pending),
                        total - completed_count - len(pending),
                    )
                )

        if self._stop_requested:
            for task in pending:
                task.cancel()

        self.root.after(0, self._check_finished)

    def _check_finished(self) -> None:
        self._running = False
        self._start_btn.configure(state=NORMAL)
        self._stop_btn.configure(state=DISABLED)

    def _poll_results(self) -> None:
        try:
            while True:
                result = self._result_queue.get_nowait()
                self._results.append(result)
                self._add_result_to_tree(result)
                alive = sum(1 for r in self._results if r.status == ProxyStatus.ALIVE)
                dead = sum(1 for r in self._results if r.status == ProxyStatus.DEAD)
                timeout = sum(1 for r in self._results if r.status == ProxyStatus.TIMEOUT)
                self._update_stats(alive, dead, timeout)
                self._progress_var.set(len(self._results))
                self._progress_label.configure(text=f"{len(self._results)} / {len(self._proxies)}")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_results)

    def _add_result_to_tree(self, result: CheckResult) -> None:
        status_val = result.status.value
        tag = status_val
        values = (
            result.proxy,
            result.protocol,
            status_val,
            f"{result.latency_ms:.0f}" if result.latency_ms is not None else "-",
            f"{result.connect_ms:.0f}" if result.connect_ms is not None else "-",
            result.error or "",
        )
        self._tree.insert("", END, values=values, tags=(tag,))

    def _update_stats(self, alive: int, dead: int, timeout: int) -> None:
        self._alive_label.configure(text=f"Alive: {alive}")
        self._dead_label.configure(text=f"Dead: {dead}")
        self._timeout_label.configure(text=f"Timeout: {timeout}")
        latencies = [r.latency_ms for r in self._results if r.latency_ms is not None]
        if latencies:
            import statistics

            median = statistics.median(latencies)
            self._median_label.configure(text=f"Median: {median:.0f}ms")
        else:
            self._median_label.configure(text="Median: -")

    def _save_alive_proxies(self) -> None:
        alive = [r for r in self._results if r.status == ProxyStatus.ALIVE]
        if not alive:
            messagebox.showinfo("No Alive Proxies", "No alive proxies to save.")
            return

        path = self._output_path_var.get()
        if not path:
            path = filedialog.asksaveasfilename(
                title="Save Alive Proxies",
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
                defaultextension=".txt",
            )
        if not path:
            return

        sorted_results = sort_results(alive, "latency")
        with open(path, "w", encoding="utf-8") as f:
            for r in sorted_results:
                f.write(f"{r.proxy}\n")
        messagebox.showinfo("Saved", f"Saved {len(sorted_results)} alive proxies to:\n{path}")

    def _export_json(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export JSON", filetypes=[("JSON files", "*.json")], defaultextension=".json"
        )
        if not path:
            return
        from proxy_checker.output import _result_to_dict

        data = [_result_to_dict(r) for r in self._results]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        messagebox.showinfo("Saved", f"Exported {len(data)} results to:\n{path}")

    def _export_csv(self) -> None:

        path = filedialog.asksaveasfilename(
            title="Export CSV", filetypes=[("CSV files", "*.csv")], defaultextension=".csv"
        )
        if not path:
            return
        from proxy_checker.output import _result_to_dict

        if self._results:
            fieldnames = list(_result_to_dict(self._results[0]).keys())
            with open(path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for r in self._results:
                    writer.writerow(_result_to_dict(r))
        messagebox.showinfo("Saved", f"Exported {len(self._results)} results to:\n{path}")

    def _sort_tree(self, col: str) -> None:
        items = [(self._tree.set(item, col), item) for item in self._tree.get_children("")]
        try:
            items.sort(
                key=lambda x: (
                    float(x[0])
                    if x[0].replace(".", "").replace("-", "").isdigit()
                    else x[0].lower()
                )
            )
        except (ValueError, AttributeError):
            items.sort(key=lambda x: x[0].lower())

        for i, (_, item) in enumerate(items):
            self._tree.move(item, "", i)


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    root = tk.Tk()
    ProxyCheckerGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
