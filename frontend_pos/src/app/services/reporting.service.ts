import { Injectable, signal } from '@angular/core';
import * as XLSX from 'xlsx';
import { jsPDF } from 'jspdf';
import { AuthService } from './auth.service';

export type ImpresionAlCobrar = 'auto_ticket' | 'auto_nota' | 'preguntar' | 'nada';

export interface ConfigPOS {
  formatoImpresion: 'ticket' | 'nota' | 'preguntar';
  impresionAlCobrar: ImpresionAlCobrar;
  limpiarCarritoAutomaticamente: boolean;
}

export interface DocHeader {
  title: string;
  subtitle?: string;
  filters?: { label: string; value: string }[];
  sectionKey?: string;
}

const CONFIG_KEY = 'config_pos';

@Injectable({ providedIn: 'root' })
export class ReportingService {
  private readonly EMPRESA = 'Ferretería Unión';
  private readonly SLOGAN = 'Materiales y suministros de ferretería';
  private readonly COLOR_BRAND = '#FD7B41';
  private readonly FONT = 'helvetica';

  private _config = signal<ConfigPOS>({
    formatoImpresion: 'ticket',
    impresionAlCobrar: 'auto_ticket',
    limpiarCarritoAutomaticamente: true,
  });

  constructor(private auth: AuthService) {
    this.loadConfig();
  }

  private loadConfig() {
    const stored = localStorage.getItem(CONFIG_KEY);
    if (stored) {
      try {
        this._config.set(JSON.parse(stored));
      } catch { /* ignore */ }
    }
  }

  private formatLocalDate(d: Date): string {
    const ye = d.getFullYear();
    const mo = String(d.getMonth() + 1).padStart(2, '0');
    const da = String(d.getDate()).padStart(2, '0');
    return `${ye}-${mo}-${da}`;
  }

  get config(): ConfigPOS {
    return this._config();
  }

  saveConfig(config: Partial<ConfigPOS>) {
    const updated = { ...this._config(), ...config };
    this._config.set(updated);
    localStorage.setItem(CONFIG_KEY, JSON.stringify(updated));
  }

  getCurrentUsername(): string {
    const userRole = sessionStorage.getItem('user_role');
    const currentUser = this.auth.getUser();
    if (currentUser) {
      const rol = userRole || currentUser.rol || 'Administrador';
      const capitalized = rol.charAt(0).toUpperCase() + rol.slice(1);
      const nombre = currentUser.nombreCompleto || currentUser.username || '';
      return nombre ? `${capitalized}: ${nombre}` : capitalized;
    }
    return 'Administrador';
  }

  private getUserInfo(): { usuario: string; fecha: string } {
    const now = new Date();
    return {
      usuario: this.getCurrentUsername(),
      fecha: now.toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
    };
  }

  private buildHeader(doc: jsPDF, header: DocHeader): number {
    const pageW = doc.internal.pageSize.getWidth();
    const margin = 14;
    let y = margin;

    doc.setFillColor(255, 255, 255);
    doc.rect(0, 0, pageW, 22, 'F');

    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(16);
    doc.setTextColor(0, 0, 0);
    doc.text(this.EMPRESA, margin, 8);

    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(9);
    doc.setTextColor(100, 100, 100);
    doc.text(this.SLOGAN, margin, 14);

    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(13);
    doc.setTextColor(0, 0, 0);
    const titleX = pageW / 2;
    doc.text(String(header.title), titleX, 8, { align: 'center' });
    if (header.subtitle) {
      doc.setFontSize(9);
      doc.setTextColor(80, 80, 80);
      doc.text(String(header.subtitle || ''), titleX, 14, { align: 'center' });
    }

    const info = this.getUserInfo();
    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(7.5);
    doc.setTextColor(120, 120, 120);
    doc.text(`Fecha: ${info.fecha}`, pageW - margin, 8, { align: 'right' });
    doc.text(info.usuario, pageW - margin, 14, { align: 'right' });

y = 20;
     doc.setDrawColor(239, 68, 68);
     doc.setLineWidth(1.5);
     doc.line(margin, y, pageW - margin, y);
    y += 6;

    if (header.filters?.length) {
      doc.setFontSize(7.5);
      doc.setTextColor(80, 80, 80);
      const filtroText = header.filters.map(f => `${f.label}: ${f.value}`).join('   |   ');
      doc.text(filtroText, margin, y + 2);
      y += 5;
    }

    return y;
  }

 private buildReportHeader(doc: jsPDF, title: string, subtitle?: string, centerY = 36): number {
    const pageW = doc.internal.pageSize.getWidth();
    const margin = 18;
    let y = 14;

    // Fondo blanco para la cabecera
    doc.setFillColor(255, 255, 255);
    doc.rect(0, 0, pageW, centerY + 8, 'F');

    // Logo / Empresa (Izquierda)
    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(16);
    doc.setTextColor(0, 0, 0);
    doc.text(this.EMPRESA, margin, y + 4);

    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(9);
    doc.setTextColor(100, 100, 100);
    doc.text(this.SLOGAN, margin, y + 10);

    // Fecha / Usuario (Derecha)
    const info = this.getUserInfo();
    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(8);
    doc.setTextColor(120, 120, 120);
    doc.text(`Fecha: ${info.fecha}`, pageW - margin, y + 4, { align: 'right' });
    doc.text(info.usuario, pageW - margin, y + 10, { align: 'right' });

    // Título Principal (Centro)
    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(14);
    doc.setTextColor(0, 0, 0);
    // Lo bajamos un poquito para que quede centrado entre los datos de arriba y la línea roja
    doc.text(title, pageW / 2, centerY - 2, { align: 'center' });
    
    // Línea Roja Separadora
    let lineY = centerY + 4;
    doc.setDrawColor(253, 123, 65);
    doc.setLineWidth(1.5);
    doc.line(margin, lineY, pageW - margin, lineY);

    // Retornamos la coordenada Y para que empiece el resto del contenido
    return lineY + 6;
  }

  private buildTableHeader(doc: jsPDF, cols: { header: string; width: number }[], startY: number): number {
    const margin = 18;
    doc.setFillColor(245, 245, 245);
    doc.rect(margin, startY, doc.internal.pageSize.getWidth() - margin * 2, 7, 'F');

    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(8);
    doc.setTextColor(60, 60, 60);
    let x = margin + 3;
    cols.forEach(col => {
      this.drawCellRecortado(doc, col.header, x, startY + 4.8, col.width - 2);
      x += col.width;
    });
    return startY + 7;
  }

  private drawCellRecortado(doc: jsPDF, text: any, x: number, y: number, maxWidth: number) {
    let t = String(text ?? '');
    if (doc.getTextWidth(t) <= maxWidth) { doc.text(t, x, y); return; }
    let cand = t;
    while (cand.length > 1 && doc.getTextWidth(cand + '…') > maxWidth) {
      cand = cand.slice(0, -1);
    }
    doc.text(cand + '…', x, y);
  }

  private buildFooter(doc: jsPDF, startX?: number) {
    const pageW = doc.internal.pageSize.getWidth();
    const pageH = doc.internal.pageSize.getHeight();
    const margin = startX ?? 18;

    doc.setDrawColor(180, 180, 180);
    doc.setLineWidth(0.3);
    doc.line(margin, pageH - 18, pageW - margin, pageH - 18);

    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(7.5);
    doc.setTextColor(120, 120, 120);

    const totalPages = doc.getNumberOfPages();
    for (let i = 1; i <= totalPages; i++) {
      doc.setPage(i);
      doc.text(`Pág. ${i} de ${totalPages}`, pageW - margin, pageH - 14, { align: 'right' });
      doc.text('Firma Responsable: _________________', margin, pageH - 14);
      doc.text(`Fecha de Emisión: ${new Date().toLocaleDateString('es-BO')}`, margin, pageH - 10);
      doc.text('Ferretería Unión — Sistema POS', pageW / 2, pageH - 10, { align: 'center' });
    }
  }

  private buildPdf(): jsPDF {
    return new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'letter' });
  }

  // --- FUNCIONES GENÉRICAS PARA REPORTES (VENTAS, CLIENTES, ETC) ---

  generarPdf(
    header: DocHeader,
    columns: { header: string; width: number }[],
    data: Record<string, any>[],
    filename: string,
    orientation: 'portrait' | 'landscape' = 'landscape'
  ) {
    this.procesarReporteGenerico(header, columns, data, filename, 'descargar', orientation);
  }

  imprimirPdf(
    header: DocHeader,
    columns: { header: string; width: number }[],
    data: Record<string, any>[],
    filename: string,
    orientation: 'portrait' | 'landscape' = 'landscape'
  ) {
    this.procesarReporteGenerico(header, columns, data, filename, 'imprimir', orientation);
  }

  private procesarReporteGenerico(
    header: DocHeader,
    columns: { header: string; width: number }[],
    data: Record<string, any>[],
    filename: string,
    accion: 'imprimir' | 'descargar',
    orientation: 'portrait' | 'landscape'
  ) {
    const doc = new jsPDF({ orientation, unit: 'mm', format: 'letter' });
    const margin = 18;
    const pageW = doc.internal.pageSize.getWidth();
    const pageH = doc.internal.pageSize.getHeight();
    const lineH = 7; // Aumentamos la altura de la fila para que respire mejor

    let y = this.buildReportHeader(doc, header.title, header.subtitle);
    if (header.filters?.length) {
      doc.setFontSize(7.5);
      doc.setTextColor(80, 80, 80);
      const filtroText = header.filters.map(f => `${f.label}: ${f.value}`).join('   |   ');
      doc.text(filtroText, margin, y);
      y += 6;
    }

   // Función auxiliar para dibujar la cabecera de la tabla (Gris amigable con impresora)
    const drawTableHeader = () => {
      doc.setFillColor(235, 235, 235); // Gris claro para ahorrar tinta
      doc.rect(margin, y, pageW - margin * 2, 8, 'F');
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(8.5);
      doc.setTextColor(60, 60, 60); // Texto gris oscuro para que contraste bien
      let x = margin + 3;
      columns.forEach(col => {
        this.drawCellRecortado(doc, col.header, x, y + 5.5, col.width - 2);
        x += col.width;
      });
      y += 8;
    };

    const seccionKey = header.sectionKey;
    if (!seccionKey) drawTableHeader();

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(8);

    let seccionActual: string = seccionKey ? '\u0000' : '';
    const drawSection = (label: string) => {
      if (y > pageH - 25) {
        doc.addPage();
        y = margin;
        y = this.buildReportHeader(doc, header.title, header.subtitle);
        if (header.filters?.length) {
          doc.setFontSize(7.5);
          doc.setTextColor(80, 80, 80);
          const filtroText = header.filters.map(f => `${f.label}: ${f.value}`).join('   |   ');
          doc.text(filtroText, margin, y);
          y += 6;
        }
      }
      doc.setFillColor(253, 123, 65);
      doc.roundedRect(margin, y, pageW - margin * 2, 7, 1.2, 1.2, 'F');
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(9);
      doc.setTextColor(255, 255, 255);
      doc.text(label, margin + 3, y + 4.8);
      y += 7;
      drawTableHeader();
    };

    // Iteramos sobre los datos
    data.forEach((row, idx) => {
      if (y > pageH - 25) {
        doc.addPage();
        y = margin;
        y = this.buildReportHeader(doc, header.title, header.subtitle);
        if (header.filters?.length) {
          doc.setFontSize(7.5);
          doc.setTextColor(80, 80, 80);
          const filtroText = header.filters.map(f => `${f.label}: ${f.value}`).join('   |   ');
          doc.text(filtroText, margin, y);
          y += 6;
        }
        drawTableHeader();
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(8);
      }

      if (seccionKey) {
        const sec = String(row[seccionKey] ?? '').trim();
        if (sec !== seccionActual) {
          seccionActual = sec;
          drawSection(sec || '(Sin categoría)');
        }
      }

      // 1. PRIMERO dibujamos el fondo gris de la fila (para que quede debajo del texto)
      if (idx % 2 === 0) {
        doc.setFillColor(248, 250, 252);
        doc.rect(margin, y, pageW - margin * 2, lineH, 'F');
      }

      // 2. DESPUÉS escribimos el texto encima
      doc.setTextColor(55, 65, 81); // Gris oscuro para el texto
      let x = margin + 3;
      const values = columns.map((col, i) => {
        if (Array.isArray(row)) return row[i];
        if (row[col.header] !== undefined) return row[col.header];
        return (Object.values(row))[i];
      });
      
      values.forEach((val, i) => {
        this.drawCellRecortado(doc, val, x, y + 4.5, (columns[i]?.width ?? 20) - 2);
        x += columns[i]?.width ?? 20;
      });
      
      y += lineH;
    });

    this.buildFooter(doc);

    // Salida
    if (accion === 'descargar') {
      doc.save(filename);
    } else {
      const blob = doc.output('blob');
      const url = URL.createObjectURL(blob);
      const printWindow = window.open('', '_blank');
      if (!printWindow) { URL.revokeObjectURL(url); return; }
      printWindow.document.write(`<!DOCTYPE html><html><head><title>${filename}</title><style>body{margin:0;padding:0}embed{width:100vw;height:100vh;display:block}</style></head><body><embed src="${url}" type="application/pdf"></body></html>`);
      printWindow.document.close();
      printWindow.focus();
      const doPrint = () => {
        printWindow.print();
        printWindow.onafterprint = () => {
          URL.revokeObjectURL(url);
          printWindow.close();
        };
      };
      printWindow.addEventListener('load', doPrint);
      setTimeout(doPrint, 2000);
    }
  }
  generarExcel(header: DocHeader, columns: { key: string; header: string }[], data: Record<string, any>[], filename: string) {
    const info = this.getUserInfo();

    const empresaRow = [this.EMPRESA, '', '', '', header.title];
    const filtersRow = header.filters?.map(f => `${f.label}: ${f.value}`).join('   ') || '';
    const metaRow = [`${info.usuario}`, '', '', '', `Generado: ${info.fecha}`];

    const headers = columns.map(c => c.header);
    const rows = data.map(item => columns.map(c => item[c.key] ?? ''));

    const wsData = [
      empresaRow,
      [filtersRow, '', '', '', ''],
      metaRow,
      [],
      headers,
      ...rows,
    ];

    const ws = XLSX.utils.aoa_to_sheet(wsData);
    ws['!cols'] = columns.map(() => ({ wch: 20 }));

    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, header.title.substring(0, 31));
    XLSX.writeFile(wb, filename);
  }

  generarTicket(html: string, filename: string) {
    const win = window.open('', '_blank');
    if (!win) return;
    win.document.write(html);
    win.document.close();
    win.focus();
    setTimeout(() => {
      win.print();
      win.onafterprint = () => win.close();
    }, 500);
  }

  generarNotaCarta(html: string, filename: string) {
    const win = window.open('', '_blank');
    if (!win) return;
    win.document.write(html);
    win.document.close();
    win.focus();
    setTimeout(() => {
      win.print();
      win.onafterprint = () => win.close();
    }, 500);
  }

  getConfig(): ConfigPOS {
    return this._config();
  }

  getImpresionAlCobrar(): ImpresionAlCobrar {
    return this._config().impresionAlCobrar;
  }

  debeLimpiarAutomaticamente(): boolean {
    return this._config().limpiarCarritoAutomaticamente;
  }

  getFormatoPreferido(): 'ticket' | 'nota' {
    const cfg = this._config();
    if (cfg.formatoImpresion === 'preguntar') return 'ticket';
    return cfg.formatoImpresion as 'ticket' | 'nota';
  }

  imprimirArqueoTicket(rz: any, tabActiva: 'resumen' | 'detalle') {
    const now = new Date();
    const fecha = now.toLocaleString('es-BO', { timeZone: 'America/La_Paz' });
    const fmt = (iso: string) => iso ? new Date(iso).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }) : '-';

    let body = '';

    body += `<div class="header">
  <h2>ARQUEO DE CAJA${tabActiva === 'detalle' ? ' — DETALLE' : ''}</h2>
  <p>Ferretería Unión</p>
</div>
<div class="row"><span>Sesion:</span><span>${rz.sesion_id?.substring(0, 8) || '-'}</span></div>
<div class="row"><span>Apertura:</span><span>${fmt(rz.apertura_en)}</span></div>
<div class="row"><span>Cierre:</span><span>${rz.cierre_en ? fmt(rz.cierre_en) : fecha}</span></div>
<div class="row"><span>Usuario:</span><span>${rz.usuario_apertura || '-'}</span></div>
<div class="divider"></div>`;

    if (tabActiva === 'detalle') {
       body += `<div class="row"><span>Efectivo:</span><span>Bs ${(rz.resumen_ventas.efectivo || 0).toFixed(2)}</span></div>
 <div class="row"><span>QR:</span><span>Bs ${(rz.resumen_ventas.qr || 0).toFixed(2)}</span></div>
 <div class="row"><span>Transferencia:</span><span>Bs ${(rz.resumen_ventas.transferencia || 0).toFixed(2)}</span></div>
 <div class="row"><span>Tarjeta:</span><span>Bs ${(rz.resumen_ventas.tarjeta || 0).toFixed(2)}</span></div>
 <div class="divider"></div>
 <div class="row"><span>Total Ventas:</span><span>${rz.resumen_ventas.total_ventas || 0}</span></div>
 <div class="row grand-total"><span>TOTAL Bs:</span><span>Bs ${(rz.resumen_ventas.total_general || 0).toFixed(2)}</span></div>
 <div class="divider"></div>`;
     }
 
     if (tabActiva === 'resumen') {
       body += `<div class="row"><span>Efectivo:</span><span>Bs ${(rz.resumen_ventas.efectivo || 0).toFixed(2)}</span></div>
 <div class="row"><span>QR:</span><span>Bs ${(rz.resumen_ventas.qr || 0).toFixed(2)}</span></div>
 <div class="row"><span>Transferencia:</span><span>Bs ${(rz.resumen_ventas.transferencia || 0).toFixed(2)}</span></div>
 <div class="row"><span>Tarjeta:</span><span>Bs ${(rz.resumen_ventas.tarjeta || 0).toFixed(2)}</span></div>
 <div class="divider"></div>
 <div class="row"><span>Total Ventas:</span><span>${rz.resumen_ventas.total_ventas || 0}</span></div>
 <div class="row grand-total"><span>TOTAL Bs:</span><span>Bs ${(rz.resumen_ventas.total_general || 0).toFixed(2)}</span></div>`;
       
       // AGREGAR LISTA DE PRODUCTOS CONSOLIDADOS
       if (rz.productos_vendidos && rz.productos_vendidos.length > 0) {
         body += `<div class="section-title">PRODUCTOS VENDIDOS</div>`;
         rz.productos_vendidos.forEach((prod: any) => {
           body += `<div class="row"><span>${(prod.producto_nombre || '').substring(0, 20)}:</span><span>${(prod.cantidad_total || 0).toFixed(2)} x Bs ${((prod.subtotal_total || 0) / (prod.cantidad_total || 1)).toFixed(2)} = Bs ${(prod.subtotal_total || 0).toFixed(2)}</span></div>`;
         });
         body += `<div class="divider"></div>`;
       }
     } else {
      const ventas = rz.ventas || [];
      ventas.forEach((ticket: any) => {
        const hora = ticket.creado_en ? fmt(ticket.creado_en).substring(11, 16) : '-';
        body += `<div class="ticket-header">
<span class="ticket-title">#${ticket.numero_nota || '-'} | ${ticket.metodo_pago?.toUpperCase() || '-'} | ${hora} | Bs ${(ticket.total || 0).toFixed(2)}</span>
</div>`;
        (ticket.detalles || []).forEach((d: any) => {
          const nombre = (d.producto_nombre || '-').substring(0, 22);
          const nota = d.nota_adicional ? ` (${d.nota_adicional.substring(0, 10)})` : '';
          body += `<div class="ticket-row">
<span>${nombre}${nota}</span>
<span>${(d.cantidad || 0).toFixed(2)} x ${(d.subtotal / d.cantidad || 0).toFixed(2)} =</span>
<span>Bs ${(d.subtotal || 0).toFixed(2)}</span>
</div>`;
        });
        body += `<div class="ticket-divider"></div>`;
      });
      if (ventas.length === 0) {
        body += `<div class="row"><span>Sin tickets en este turno</span><span></span></div>`;
      }
    }

    body += `<div class="footer"><p>Generado: ${fmt(now.toISOString())}</p></div>`;

    const html = `<!DOCTYPE html><html><head>
<meta charset="UTF-8">
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
@media print {
  @page { margin: 0; }
  body { padding: 15mm; }
}
body { font-family: 'Courier New', Courier, monospace; width: 280px; margin: 0 auto; padding: 10px 8px; font-size: 11px; background: #fff; color: #000; }
.header { text-align: center; border-bottom: 2px solid #000; padding-bottom: 6px; margin-bottom: 8px; }
.header h2 { font-size: 12px; font-weight: bold; margin-bottom: 2px; }
.header p { font-size: 10px; }
.divider { border-top: 1px dashed #000; margin: 5px 0; }
.ticket-divider { border-top: 1px dashed #ccc; margin: 4px 0; }
.row { display: flex; justify-content: space-between; font-size: 11px; margin: 2px 0; }
.grand-total { font-size: 14px; font-weight: bold; border-top: 2px solid #000; padding-top: 4px; margin-top: 4px; }
.ticket-header { font-size: 10px; font-weight: bold; border-bottom: 1px solid #ccc; padding: 3px 0; margin: 6px 0 2px 0; }
.ticket-title { color: #000; }
.ticket-row { display: flex; justify-content: space-between; font-size: 10px; margin: 1px 0; color: #000; }
.footer { text-align: center; font-size: 9px; margin-top: 8px; padding-top: 4px; border-top: 1px dashed #000; }
</style>
</head><body>${body}</body></html>`;

    const w = window.open('', '_blank');
    if (w) { w.document.write(html); w.document.close(); w.focus(); w.onload = () => { w.print(); w.onafterprint = () => w.close(); }; }
  }

  imprimirArqueoCarta(rz: any, tabActiva: 'resumen' | 'detalle') {
    const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'letter' });
    const pageW = doc.internal.pageSize.getWidth();
    const pageH = doc.internal.pageSize.getHeight();
    const margin = 18;
    const lineH = 6;
    let y = margin;
    const info = this.getUserInfo();
    const fmt = (iso: string) => iso ? new Date(iso).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }) : '-';

    doc.setFillColor(255, 255, 255);
    doc.rect(0, 0, pageW, 30, 'F');

    doc.setFont('helvetica', 'bold');
    doc.setFontSize(16);
    doc.setTextColor(0, 0, 0);
    doc.text('Ferretería Unión', margin, 10);

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(9);
    doc.setTextColor(100, 100, 100);
    doc.text(this.SLOGAN, margin, 17);

y = this.buildReportHeader(doc, `REPORTE ARQUEO DE CAJA${tabActiva === 'detalle' ? ' — DETALLE POR TICKET' : ''}`, undefined, 38);
    y += 4;

    const addRow = (label: string, value: string, bold = false) => {
      doc.setFont('helvetica', bold ? 'bold' : 'normal');
      doc.setFontSize(9);
      doc.setTextColor(40, 40, 40);
      doc.text(label, margin, y);
      doc.text(value, pageW - margin, y, { align: 'right' });
      y += lineH;
    };

    addRow('Sesión:', rz.sesion_id?.substring(0, 8) || '-');
    addRow('Apertura:', fmt(rz.apertura_en));
    if (rz.cierre_en) addRow('Cierre:', fmt(rz.cierre_en));
    y += 4;

    doc.setDrawColor(220, 220, 220);
    doc.setLineWidth(0.3);
    doc.line(margin, y, pageW - margin, y);
    y += 6;

    addRow('Efectivo:', `Bs ${(rz.resumen_ventas.efectivo || 0).toFixed(2)}`);
    addRow('QR:', `Bs ${(rz.resumen_ventas.qr || 0).toFixed(2)}`);
    addRow('Transferencia:', `Bs ${(rz.resumen_ventas.transferencia || 0).toFixed(2)}`);
    addRow('Tarjeta:', `Bs ${(rz.resumen_ventas.tarjeta || 0).toFixed(2)}`);
    y += 4;

    doc.setDrawColor(220, 220, 220);
    doc.line(margin, y, pageW - margin, y);
    y += 6;

     addRow('Total de Ventas:', `${rz.resumen_ventas.total_ventas || 0} ticket(s)`);
     addRow('TOTAL GENERAL:', `Bs ${(rz.resumen_ventas.total_general || 0).toFixed(2)}`, true);
     addRow('Devoluciones (detalle informativo):', `Bs ${(rz.resumen_devoluciones?.total || 0).toFixed(2)}`);
     addRow('Ventas netas después de devoluciones:', `Bs ${(rz.resumen_ventas.total_neto_despues_devoluciones || 0).toFixed(2)}`, true);
     addRow('Ingresos manuales:', `Bs ${(rz.resumen_movimientos_caja?.ingresos_manuales || 0).toFixed(2)}`);
     addRow('Egresos / devoluciones efectivas:', `Bs ${(rz.resumen_movimientos_caja?.egresos || 0).toFixed(2)}`);
     addRow('Efectivo esperado:', `Bs ${(rz.efectivo_esperado || 0).toFixed(2)}`, true);
     y += 10;
 
     // AGREGAR LISTA DE PRODUCTOS CONSOLIDADOS EN MODO RESUMEN
     if (tabActiva === 'resumen' && rz.productos_vendidos && rz.productos_vendidos.length > 0) {
       doc.setFont('helvetica', 'bold');
       doc.setFontSize(10);
       doc.setTextColor(0, 0, 0);
       doc.text('PRODUCTOS VENDIDOS (CONSOLIDADO)', margin, y);
       y += 6;
       
       doc.setFillColor(245, 245, 245);
       doc.rect(margin, y - 4, pageW - margin * 2, 6, 'F');
       doc.setFont('helvetica', 'bold');
       doc.setFontSize(8);
       doc.setTextColor(60, 60, 60);
       doc.text('Producto', margin + 2, y);
       doc.text('Cantidad', margin + 60, y);
       doc.text('P. Unitario', margin + 100, y);
       doc.text('Subtotal', pageW - margin, y, { align: 'right' });
       y += 6;
       
       doc.setFont('helvetica', 'normal');
       doc.setFontSize(7);
       doc.setTextColor(40, 40, 40);
       
       rz.productos_vendidos.forEach((prod: any) => {
         if (y > pageH - 25) {
           doc.addPage();
           y = margin;
           // Re-dibujar encabezado de tabla en nueva página
           doc.setFont('helvetica', 'bold');
           doc.setFontSize(8);
           doc.setTextColor(60, 60, 60);
           doc.text('Producto', margin + 2, y);
           doc.text('Cantidad', margin + 60, y);
           doc.text('P. Unitario', margin + 100, y);
           doc.text('Subtotal', pageW - margin, y, { align: 'right' });
           y += 6;
           doc.setFont('helvetica', 'normal');
           doc.setFontSize(7);
           doc.setTextColor(40, 40, 40);
         }
         
         const nombre = (prod.producto_nombre || '').substring(0, 25);
         const cantidad = prod.cantidad_total || 0;
         const unitario = cantidad > 0 ? (prod.subtotal_total || 0) / cantidad : 0;
         const subtotal = prod.subtotal_total || 0;
         
         doc.text(nombre, margin + 2, y);
         doc.text(cantidad.toFixed(2), margin + 60, y);
         doc.text(unitario.toFixed(2), margin + 100, y);
         doc.text(subtotal.toFixed(2), pageW - margin, y, { align: 'right' });
         y += 5;
       });
       
       y += 6;
       doc.setDrawColor(220, 220, 220);
       doc.setLineWidth(0.3);
       doc.line(margin, y, pageW - margin, y);
       y += 8;
     }
 
     if (tabActiva === 'detalle') {
      const ventas = rz.ventas || [];
      if (ventas.length > 0) {
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(10);
        doc.setTextColor(0, 0, 0);
        doc.text('Detalle de Tickets', margin, y);
        y += 6;

        doc.setFillColor(245, 245, 245);
        doc.rect(margin, y - 4, pageW - margin * 2, 6, 'F');
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(8);
        doc.setTextColor(60, 60, 60);
        doc.text('Ticket', margin + 2, y);
        doc.text('Metodo', margin + 50, y);
        doc.text('Hora', margin + 90, y);
        doc.text('Total', pageW - margin, y, { align: 'right' });
        y += 6;

        ventas.forEach((ticket: any) => {
          if (y > pageH - 25) {
            doc.setFont('helvetica', 'normal');
            doc.setFontSize(7);
            doc.setTextColor(120, 120, 120);
            doc.text('Continúa...', pageW / 2, pageH - 10, { align: 'center' });
            doc.addPage();
            y = margin;
          }

          doc.setDrawColor(220, 220, 220);
          doc.setLineWidth(0.3);
          doc.line(margin, y, pageW - margin, y);
          y += 3;

          doc.setFont('helvetica', 'bold');
          doc.setFontSize(8.5);
          doc.setTextColor(0, 0, 0);
          doc.text(`#${ticket.numero_nota || '-'}`, margin + 2, y);
          doc.setFont('helvetica', 'normal');
          doc.text(ticket.metodo_pago?.toUpperCase() || '-', margin + 50, y);
          doc.text(ticket.creado_en?.substring(11, 16) || '-', margin + 90, y);
          doc.text(`Bs ${(ticket.total || 0).toFixed(2)}`, pageW - margin, y, { align: 'right' });
          y += 5;
          if (ticket.total_devuelto > 0) {
            doc.setFontSize(7);
            doc.text(`Devuelto Bs ${(ticket.total_devuelto || 0).toFixed(2)} · Neto Bs ${(ticket.total_neto || 0).toFixed(2)}`, margin + 4, y);
            y += 4;
          }

          doc.setFont('helvetica', 'normal');
          doc.setFontSize(7.5);
          doc.setTextColor(60, 60, 60);
          (ticket.detalles || []).forEach((d: any) => {
            const nombre = (d.producto_nombre || '-').substring(0, 35);
            const unitario = d.cantidad > 0 ? d.subtotal / d.cantidad : 0;
            doc.text(`${nombre}  ${(d.cantidad || 0).toFixed(2)} x ${unitario.toFixed(2)} =`, margin + 4, y);
            doc.text(`Bs ${(d.subtotal || 0).toFixed(2)}`, pageW - margin, y, { align: 'right' });
            y += 4.5;
            if (d.monto_devuelto > 0) {
              doc.text(`Devolución: ${d.cantidad_devuelta || 0} ud. · Bs ${(d.monto_devuelto || 0).toFixed(2)}`, margin + 8, y);
              y += 4;
            }
          });
          y += 3;
        });
      }
    }

    if (rz.movimientos?.length > 0) {
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(10);
      doc.setTextColor(0, 0, 0);
      if (y > pageH - 30) { doc.addPage(); y = margin; }
      doc.text('Movimientos Manuales', margin, y);
      y += 6;

      const movCols = [
        { header: 'Tipo', w: 30 }, { header: 'Monto', w: 35 },
        { header: 'Concepto', w: 75 }, { header: 'Hora', w: 30 }
      ];
      doc.setFillColor(245, 245, 245);
      doc.rect(margin, y - 4, pageW - margin * 2, 6, 'F');
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(8);
      doc.setTextColor(60, 60, 60);
      let x = margin + 2;
      movCols.forEach(c => { doc.text(c.header, x, y); x += c.w; });
      y += 6;

      doc.setFont('helvetica', 'normal');
      doc.setFontSize(8);
      doc.setTextColor(40, 40, 40);
      rz.movimientos.forEach((m: any) => {
        x = margin + 2;
        doc.text(m.tipo?.toUpperCase() || '-', x, y); x += movCols[0].w;
        doc.text(`${m.tipo === 'ingreso' ? '+' : '-'} Bs ${(m.monto || 0).toFixed(2)}`, x, y); x += movCols[1].w;
        doc.text((m.concepto || '-').substring(0, 40), x, y); x += movCols[2].w;
        doc.text(m.created_at?.substring(11, 16) || '-', x, y);
        y += lineH;
        (m.auditorias || []).forEach((a: any) => {
          if (y > pageH - 25) { doc.addPage(); y = margin; }
          doc.setFontSize(7);
          doc.text(`Corrección por ${a.usuario_nombre || a.usuario_id}: ${a.motivo}`, margin + 4, y);
          y += 4;
          doc.text(`Antes: ${a.valores_anteriores?.tipo} Bs ${a.valores_anteriores?.monto} · Después: ${a.valores_nuevos?.tipo} Bs ${a.valores_nuevos?.monto}`, margin + 6, y);
          y += 4;
        });
      });
      y += 6;
    }

    if (rz.anulaciones?.length > 0) {
      if (y > pageH - 35) { doc.addPage(); y = margin; }
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(10);
      doc.text('Anulaciones y correcciones de ventas', margin, y);
      y += 6;
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(7.5);
      rz.anulaciones.forEach((a: any) => {
        if (y > pageH - 20) { doc.addPage(); y = margin; }
        doc.text(`#${a.numero_nota || '-'} ${a.tipo} · Bs ${(a.monto || 0).toFixed(2)} · ${a.usuario_nombre || '-'} · ${(a.motivo || '').substring(0, 60)}`, margin + 2, y);
        y += 4.5;
      });
      y += 3;
    }

    doc.setDrawColor(180, 180, 180);
    doc.setLineWidth(0.3);
    doc.line(margin, pageH - 20, pageW - margin, pageH - 20);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(8);
    doc.setTextColor(120, 120, 120);
    doc.text('Firma Responsable: ____________________', margin, pageH - 14);
    doc.text(`Emitido: ${new Date().toLocaleDateString('es-BO')}`, margin, pageH - 10);
    doc.text('Ferretería Unión — Sistema POS', pageW / 2, pageH - 10, { align: 'center' });

    const blob = doc.output('blob');
    const url = URL.createObjectURL(blob);
    const win = window.open(url, '_blank');
    if (win) {
      win.onload = () => { win.print(); win.onafterprint = () => { URL.revokeObjectURL(url); win.close(); }; };
    }
  }

 imprimirHistorialCaja(turnos: any[]) {
    this.generarReporteHistorial(turnos, 'imprimir');
  }

  descargarHistorialPDF(turnos: any[]) {
    this.generarReporteHistorial(turnos, 'descargar');
  }

  // --- NUEVA LÓGICA UNIFICADA Y CORREGIDA ---
  private generarReporteHistorial(turnos: any[], accion: 'imprimir' | 'descargar') {
    const now = new Date();
    const fmt = (iso: string) => iso ? new Date(iso).toLocaleString('es-BO', { timeZone: 'America/La_Paz' }) : '-';
    const calcDiff = (s: any) => {
      const apertura = Number(s.monto_apertura) || 0;
      const real = Number(s.monto_real) || 0;
      const diff = real - apertura;
      return `${diff > 0 ? '+' : ''}${diff.toFixed(2)}`;
    };

    const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'letter' });
    const pageW = doc.internal.pageSize.getWidth();
    const pageH = doc.internal.pageSize.getHeight();
    const margin = 18;
    const lineH = 7; // Altura de fila
    let y = margin;

    // 1. Cabecera principal
    y = this.buildReportHeader(doc, 'HISTORIAL DE TURNOS DE CAJA', undefined, 30);
    y += 8;

    const cols = [
      { header: 'Fecha Apertura', w: 45 },
      { header: 'Fecha Cierre', w: 45 },
      { header: 'Monto Apertura', w: 35 },
      { header: 'Monto Cierre', w: 35 },
      { header: 'Diferencia', w: 30 },
      { header: 'Estado', w: 25 },
    ];

    // Función para dibujar la cabecera de la tabla (Gris amigable con impresora)
    const drawTableHeader = () => {
      doc.setFillColor(235, 235, 235); // Gris claro
      doc.rect(margin, y, pageW - margin * 2, 8, 'F');
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(8.5);
      doc.setTextColor(60, 60, 60); // Texto gris oscuro
      let x = margin + 3;
      cols.forEach(c => { doc.text(c.header, x, y + 5.5); x += c.w; });
      y += 8;
    };
    // Dibujar primera cabecera de tabla
    drawTableHeader();

    doc.setFont('helvetica', 'normal');
    doc.setFontSize(8);

    // 2. Filas de datos
    turnos.forEach((s: any, idx: number) => {
      // Salto de página
      if (y > pageH - 25) {
        doc.addPage();
        y = margin;
        drawTableHeader();
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(8);
      }

      // IMPORTANTE: Fondo intercalado dibujado UNA SOLA VEZ antes de las letras
      if (idx % 2 === 0) {
        doc.setFillColor(248, 250, 252); // Gris muy sutil
        doc.rect(margin, y, pageW - margin * 2, lineH, 'F');
      }

      let x = margin + 3;
      const row = [
        fmt(s.apertura_en),
        s.cierre_en ? fmt(s.cierre_en) : '-',
        `Bs ${Number(s.monto_apertura || 0).toFixed(2)}`,
        s.monto_real != null ? `Bs ${Number(s.monto_real || 0).toFixed(2)}` : '-',
        s.monto_real != null ? `Bs ${calcDiff(s)}` : '-',
        s.estado?.toUpperCase() || '-'
      ];

      // Escribir las celdas
      row.forEach((val, i) => {
        // Colores condicionales para montos
        if (i === 4 && val !== '-') {
          if (val.includes('+')) doc.setTextColor(16, 185, 129); // Verde
          else if (val.includes('-') && val !== '-') doc.setTextColor(220, 38, 38); // Rojo
          else doc.setTextColor(55, 65, 81);
        } else if (i === 5) {
          if (val === 'CERRADA') doc.setTextColor(220, 38, 38);
          else doc.setTextColor(16, 185, 129);
        } else {
          doc.setTextColor(55, 65, 81); // Texto normal
        }

        doc.text(String(val).substring(0, 45), x, y + 5);
        x += cols[i].w;
      });
      y += lineH;
    });

    // 3. Footer
    doc.setDrawColor(180, 180, 180);
    doc.setLineWidth(0.3);
    doc.line(margin, pageH - 14, pageW - margin, pageH - 14);
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(7.5);
    doc.setTextColor(120, 120, 120);
    doc.text('Firma Responsable: ____________________', margin, pageH - 10);
    doc.text(`Emitido: ${now.toLocaleDateString('es-BO')}`, margin, pageH - 6);
    doc.text('Ferretería Unión — Sistema POS', pageW / 2, pageH - 6, { align: 'center' });

    // 4. Salida (Descarga o Impresión)
    if (accion === 'descargar') {
      doc.save(`historial_turnos_${this.formatLocalDate(now)}.pdf`);
    } else {
      const blob = doc.output('blob');
      const url = URL.createObjectURL(blob);
      const printWindow = window.open('', '_blank');
      if (!printWindow) { URL.revokeObjectURL(url); return; }
      printWindow.document.write(`<!DOCTYPE html><html><head><title>Imprimir Historial</title><style>body{margin:0;padding:0}embed{width:100vw;height:100vh;display:block}</style></head><body><embed src="${url}" type="application/pdf"></body></html>`);
      printWindow.document.close();
      printWindow.focus();
      const doPrint = () => {
        printWindow.print();
        printWindow.onafterprint = () => {
          URL.revokeObjectURL(url);
          printWindow.close();
        };
      };
      printWindow.addEventListener('load', doPrint);
      setTimeout(doPrint, 2000);
    }
  }
}
