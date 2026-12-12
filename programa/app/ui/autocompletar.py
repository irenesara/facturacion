"""Widget de entrada con autocompletado predictivo para Tkinter."""

import tkinter as tk
from tkinter import ttk
from typing import Callable, List, Tuple, Any, Optional


class CampoAutocompletar(ttk.Entry):
    """Entry reutilizable que muestra sugerencias desplegables al escribir.

    - buscar(texto) -> list[(etiqueta, valor)]
    - al_elegir(valor)
    - Navegación con flechas arriba/abajo, selección con Intro o Tab, cierre con Esc.
    - Nunca altera el texto escrito a menos que se elija explícitamente una sugerencia.
    """

    def __init__(
        self,
        master=None,
        buscar: Optional[Callable[[str], List[Tuple[str, Any]]]] = None,
        al_elegir: Optional[Callable[[Any], None]] = None,
        **kwargs,
    ):
        super().__init__(master, **kwargs)
        self.buscar = buscar
        self.al_elegir = al_elegir

        self._popup: Optional[tk.Toplevel] = None
        self._listbox: Optional[tk.Listbox] = None
        self._resultados: List[Tuple[str, Any]] = []

        # Enlazar eventos de teclado y foco
        self.bind("<KeyRelease>", self._on_key_release)
        self.bind("<Down>", self._on_down)
        self.bind("<Up>", self._on_up)
        self.bind("<Return>", self._on_return)
        self.bind("<Tab>", self._on_tab)
        self.bind("<Escape>", self._on_escape)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Destroy>", lambda _: self._cerrar_popup())

    def _on_key_release(self, event: tk.Event):
        # Ignorar teclas especiales de control y navegación
        teclas_ignoradas = (
            "Up",
            "Down",
            "Return",
            "Tab",
            "Escape",
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Alt_L",
            "Alt_R",
            "Caps_Lock",
            "Left",
            "Right",
            "Home",
            "End",
        )
        if event.keysym in teclas_ignoradas:
            return

        texto = self.get().strip()
        if len(texto) < 1 or not self.buscar:
            self._cerrar_popup()
            return

        resultados = self.buscar(texto)
        if not resultados:
            self._cerrar_popup()
            return

        self._resultados = resultados[:8]
        self._mostrar_popup()

    def _mostrar_popup(self):
        # Si el popup no existe, crearlo
        if not self._popup or not self._popup.winfo_exists():
            self._popup = tk.Toplevel(self)
            self._popup.wm_overrideredirect(True)
            try:
                self._popup.wm_attributes("-topmost", True)
            except Exception:
                pass

            frame_borde = tk.Frame(self._popup, bg="#CBD5E0", bd=1)
            frame_borde.pack(fill=tk.BOTH, expand=True)

            self._listbox = tk.Listbox(
                frame_borde,
                font=("Helvetica", 9),
                selectmode=tk.SINGLE,
                activestyle="none",
                bg="#FFFFFF",
                fg="#1A202C",
                selectbackground="#2B6CB0",
                selectforeground="#FFFFFF",
                bd=0,
                highlightthickness=0,
            )
            self._listbox.pack(fill=tk.BOTH, expand=True)
            self._listbox.bind("<ButtonRelease-1>", self._on_click_item)

        # Reposicionar el popup debajo del Entry
        self.update_idletasks()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height()
        ancho = max(self.winfo_width(), 260)
        alto = min(len(self._resultados), 8) * 22 + 4

        self._popup.geometry(f"{ancho}x{alto}+{x}+{y}")

        # Llenar elementos
        self._listbox.delete(0, tk.END)
        for etiqueta, _ in self._resultados:
            self._listbox.insert(tk.END, f"  {etiqueta}")

        self._listbox.selection_clear(0, tk.END)
        self._popup.deiconify()
        self._popup.lift()

    def _on_down(self, event: tk.Event):
        if not self._popup_visible():
            return None
        tam = self._listbox.size()
        if tam == 0:
            return None

        sel = self._listbox.curselection()
        if not sel:
            sig = 0
        else:
            sig = (sel[0] + 1) % tam

        self._listbox.selection_clear(0, tk.END)
        self._listbox.selection_set(sig)
        self._listbox.activate(sig)
        self._listbox.see(sig)
        return "break"

    def _on_up(self, event: tk.Event):
        if not self._popup_visible():
            return None
        tam = self._listbox.size()
        if tam == 0:
            return None

        sel = self._listbox.curselection()
        if not sel:
            sig = tam - 1
        else:
            sig = (sel[0] - 1) % tam

        self._listbox.selection_clear(0, tk.END)
        self._listbox.selection_set(sig)
        self._listbox.activate(sig)
        self._listbox.see(sig)
        return "break"

    def _on_return(self, event: tk.Event):
        if self._popup_visible():
            sel = self._listbox.curselection()
            if sel:
                self._elegir_indice(sel[0])
                return "break"
            else:
                self._cerrar_popup()
        return None

    def _on_tab(self, event: tk.Event):
        if self._popup_visible():
            sel = self._listbox.curselection()
            if sel:
                self._elegir_indice(sel[0])
                return "break"
            else:
                self._cerrar_popup()
        return None

    def _on_escape(self, event: tk.Event):
        if self._popup_visible():
            self._cerrar_popup()
            return "break"
        return None

    def _on_click_item(self, event: tk.Event):
        if not self._listbox:
            return
        idx = self._listbox.nearest(event.y)
        if 0 <= idx < len(self._resultados):
            self._elegir_indice(idx)

    def _elegir_indice(self, idx: int):
        if 0 <= idx < len(self._resultados):
            _, valor = self._resultados[idx]
            self._cerrar_popup()
            if self.al_elegir:
                self.al_elegir(valor)

    def _on_focus_out(self, event: tk.Event):
        # Verificar después de 150ms si el foco pasó a otro widget para cerrar el popup
        self.after(150, self._verificar_cerrar_por_foco)

    def _verificar_cerrar_por_foco(self):
        try:
            focus_widget = self.focus_get()
            if focus_widget != self and (not self._listbox or focus_widget != self._listbox):
                self._cerrar_popup()
        except Exception:
            self._cerrar_popup()

    def _popup_visible(self) -> bool:
        return bool(self._popup and self._popup.winfo_exists() and self._popup.winfo_viewable())

    def _cerrar_popup(self):
        if self._popup and self._popup.winfo_exists():
            self._popup.destroy()
        self._popup = None
        self._listbox = None

