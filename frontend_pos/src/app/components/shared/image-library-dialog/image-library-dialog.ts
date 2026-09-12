import { CommonModule } from '@angular/common';
import { Component, Inject, OnDestroy, OnInit } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { finalize } from 'rxjs/operators';

import { ImageLibraryItem, ImageLibraryService } from '../../../services/image-library.service';

export interface ImageLibraryDialogData {
  currentUrl?: string | null;
}

@Component({
  selector: 'app-image-library-dialog',
  standalone: true,
  imports: [CommonModule, FormsModule, MatDialogModule, MatIconModule, MatProgressSpinnerModule],
  templateUrl: './image-library-dialog.html',
  styleUrl: './image-library-dialog.scss',
})
export class ImageLibraryDialog implements OnInit, OnDestroy {
  query = '';
  items: ImageLibraryItem[] = [];
  total = 0;
  loading = false;
  error = '';
  brokenImages = new Set<string>();
  private searchTimer?: ReturnType<typeof setTimeout>;

  constructor(
    private library: ImageLibraryService,
    private dialogRef: MatDialogRef<ImageLibraryDialog, string>,
    @Inject(MAT_DIALOG_DATA) readonly data: ImageLibraryDialogData,
  ) {}

  ngOnInit(): void {
    this.load();
  }

  ngOnDestroy(): void {
    if (this.searchTimer) clearTimeout(this.searchTimer);
  }

  onSearchChange(): void {
    if (this.searchTimer) clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => this.load(), 280);
  }

  clearSearch(): void {
    this.query = '';
    this.load();
  }

  select(item: ImageLibraryItem): void {
    if (!this.brokenImages.has(item.imagen_url)) this.dialogRef.close(item.imagen_url);
  }

  markBroken(url: string): void {
    this.brokenImages.add(url);
  }

  trackByUrl(_index: number, item: ImageLibraryItem): string {
    return item.imagen_url;
  }

  private load(): void {
    this.loading = true;
    this.error = '';
    this.brokenImages.clear();
    this.library.getImages(this.query).pipe(finalize(() => this.loading = false)).subscribe({
      next: response => {
        this.items = response.items || [];
        this.total = response.total || 0;
      },
      error: () => {
        this.items = [];
        this.total = 0;
        this.error = 'No se pudo cargar la biblioteca de imágenes.';
      },
    });
  }
}
