import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

export interface ImageLibraryItem {
  imagen_url: string;
  nombre: string;
  marca?: string | null;
  usos: number;
  origen: 'catalogo' | 'mi_cuenta';
}

export interface ImageLibraryResponse {
  items: ImageLibraryItem[];
  total: number;
}

@Injectable({ providedIn: 'root' })
export class ImageLibraryService {
  constructor(private http: HttpClient) {}

  getImages(query = '', limit = 100): Observable<ImageLibraryResponse> {
    let params = new HttpParams().set('limit', String(limit));
    if (query.trim()) params = params.set('q', query.trim());
    return this.http.get<ImageLibraryResponse>('/catalog/imagenes', { params });
  }
}
