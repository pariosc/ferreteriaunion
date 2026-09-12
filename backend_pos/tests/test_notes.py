import unittest
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from app.modules.notes import schemas
from app.modules.notes.router import _require_notes, _validar_catalogos


class NotesModuleTests(unittest.TestCase):
    def test_create_schema_has_safe_operational_defaults(self):
        note = schemas.NotaCreate(titulo="Entregar pedido")

        self.assertEqual(note.tipo, "informativa")
        self.assertEqual(note.estado, "pendiente")
        self.assertEqual(note.prioridad, "media")
        self.assertFalse(note.es_compartida)

    def test_invalid_catalog_value_is_rejected(self):
        note = schemas.NotaCreate(titulo="Nota", tipo="otro")

        with self.assertRaises(HTTPException) as ctx:
            _validar_catalogos(note)

        self.assertEqual(ctx.exception.status_code, 400)

    def test_user_without_notes_permission_is_rejected(self):
        user = SimpleNamespace(
            rol=SimpleNamespace(nombre="vendedor", permisos=[]),
            id=uuid4(),
        )

        with self.assertRaises(HTTPException) as ctx:
            _require_notes(user)

        self.assertEqual(ctx.exception.status_code, 403)

    def test_user_with_notes_permission_is_allowed(self):
        user = SimpleNamespace(
            rol=SimpleNamespace(nombre="vendedor", permisos=[SimpleNamespace(codigo="notas")]),
            id=uuid4(),
        )

        _require_notes(user)


if __name__ == "__main__":
    unittest.main()
