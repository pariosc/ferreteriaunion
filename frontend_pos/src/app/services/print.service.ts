import { Injectable } from '@angular/core';
import * as XLSX from 'xlsx';
import { jsPDF } from 'jspdf';
import { AuthService } from './auth.service';

export interface DocHeader {
  title: string;
  subtitle?: string;
  filters?: { label: string; value: string }[];
}

@Injectable({ providedIn: 'root' })
export class PrintService {
  private readonly EMPRESA = 'Ferretería Unión';
  private readonly SLOGAN = 'Materiales y suministros de ferretería';
  private readonly COLOR_BRAND = '#FD7B41';
  private readonly FONT = 'helvetica';

  constructor(private auth: AuthService) {}

  private getUserInfo(): { usuario: string; fecha: string } {
    const user = this.auth.getUser();
    const now = new Date();
    return {
      usuario: user?.username || 'Sistema',
      fecha: now.toLocaleString('es-BO', { timeZone: 'America/La_Paz' }),
    };
  }

  private buildHeader(doc: jsPDF, header: DocHeader): number {
    const pageW = doc.internal.pageSize.getWidth();
    const margin = 14;
    let y = margin;

    doc.setFillColor(253, 123, 65);
    doc.rect(0, 0, pageW, 18, 'F');

    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(9);
    doc.setTextColor(255, 255, 255);
    doc.text(this.EMPRESA, margin + 2, 7);

    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(8);
    doc.text(this.SLOGAN, margin + 2, 12);

    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(13);
    doc.setTextColor(255, 255, 255);
    const titleX = pageW / 2;
    doc.text(header.title, titleX, 10, { align: 'center' });
    if (header.subtitle) {
      doc.setFontSize(8);
      doc.text(header.subtitle, titleX, 15, { align: 'center' });
    }

    const info = this.getUserInfo();
    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(7);
    doc.setTextColor(220, 220, 220);
    doc.text(`Fecha: ${info.fecha}`, pageW - margin, 7, { align: 'right' });
    doc.text(`Usuario: ${info.usuario}`, pageW - margin, 12, { align: 'right' });

    y = 22;
    doc.setDrawColor(253, 123, 65);
    doc.setLineWidth(0.8);
    doc.line(margin, y, pageW - margin, y);
    y += 5;

    if (header.filters?.length) {
      doc.setFontSize(7.5);
      doc.setTextColor(80, 80, 80);
      const filtroText = header.filters.map(f => `${f.label}: ${f.value}`).join('   ·   ');
      doc.text(filtroText, margin, y + 2);
      y += 5;
    }

    return y;
  }

  private buildTableHeader(doc: jsPDF, cols: { header: string; width: number }[], startY: number): number {
    const margin = 14;
    doc.setFillColor(245, 245, 245);
    doc.rect(margin, startY, doc.internal.pageSize.getWidth() - margin * 2, 6, 'F');

    doc.setFont(this.FONT, 'bold');
    doc.setFontSize(8);
    doc.setTextColor(60, 60, 60);
    let x = margin + 2;
    cols.forEach(col => {
      doc.text(col.header, x, startY + 4.2);
      x += col.width;
    });
    return startY + 6;
  }

  private buildFooter(doc: jsPDF) {
    const pageW = doc.internal.pageSize.getWidth();
    const pageH = doc.internal.pageSize.getHeight();
    const margin = 14;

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

  generarPdf(header: DocHeader, columns: { header: string; width: number }[], data: Record<string, any>[], filename: string) {
    const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'letter' });
    const margin = 14;
    const pageW = doc.internal.pageSize.getWidth();
    const pageH = doc.internal.pageSize.getHeight();
    const lineHeight = 5.5;

    let y = this.buildHeader(doc, header);
    y = this.buildTableHeader(doc, columns, y);

    doc.setFont(this.FONT, 'normal');
    doc.setFontSize(8);
    doc.setTextColor(40, 40, 40);

    data.forEach((row, idx) => {
      if (y > pageH - 22) {
        this.buildFooter(doc);
        doc.addPage();
        y = margin;
        y = this.buildHeader(doc, header);
        y = this.buildTableHeader(doc, columns, y);
        doc.setFont(this.FONT, 'normal');
        doc.setFontSize(8);
        doc.setTextColor(40, 40, 40);
      }
      let x = margin + 2;
      const values = Object.values(row);
      values.forEach((val, i) => {
        const cellText = String(val ?? '').substring(0, 45);
        doc.text(cellText, x, y + 3.5);
        x += columns[i]?.width ?? 20;
      });
      if (idx % 2 === 0) {
        doc.setFillColor(250, 250, 250);
        doc.rect(margin, y, pageW - margin * 2, lineHeight, 'F');
      }
      y += lineHeight;
    });

    this.buildFooter(doc);
    doc.save(filename);
  }

  generarExcel(header: DocHeader, columns: { key: string; header: string }[], data: Record<string, any>[], filename: string) {
    const info = this.getUserInfo();

    const empresaRow = [this.EMPRESA, '', '', '', header.title];
    const filtersRow = header.filters?.map(f => `${f.label}: ${f.value}`).join('   ') || '';
    const metaRow = [`Usuario: ${info.usuario}`, '', '', '', `Generado: ${info.fecha}`];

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
}
