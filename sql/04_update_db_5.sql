-- =========================================================================
-- ОБНОВЛЕНИЕ БАЗЫ №5: локальное хранение файлов и поиск ВНУТРИ документов
-- Запускать после update_db_4.sql (повторный запуск безопасен).
--   1) stored_file: новый вариант хранения 'disk' (файлы лежат в папке на твоём компьютере)
--   2) stored_file.content_text: текст, извлечённый из PDF / DOCX / PPTX / XLSX / TXT / CSV
--   3) умный поиск теперь ищет и по содержимому материалов
-- =========================================================================

ALTER TABLE stored_file DROP CONSTRAINT IF EXISTS stored_file_storage_backend_check;
ALTER TABLE stored_file ADD CONSTRAINT stored_file_storage_backend_check
    CHECK (storage_backend IN ('db', 's3', 'disk'));

ALTER TABLE stored_file DROP CONSTRAINT IF EXISTS ck_file_location;
ALTER TABLE stored_file ADD CONSTRAINT ck_file_location CHECK (
    (storage_backend = 'db' AND content IS NOT NULL) OR
    (storage_backend IN ('s3', 'disk') AND storage_key IS NOT NULL));

ALTER TABLE stored_file ADD COLUMN IF NOT EXISTS content_text TEXT;

-- старые текстовые материалы (из тестовых данных) тоже становятся доступны для поиска
UPDATE stored_file
SET content_text = convert_from(content, 'UTF8')
WHERE content_text IS NULL AND storage_backend = 'db' AND kind = 'material'
  AND lower(file_name) LIKE '%.txt';

CREATE OR REPLACE VIEW v_search_docs AS
SELECT 'course'::text AS doc_type, c.course_code, c.course_name AS title,
       ''::text AS body, 0 AS ref_id
FROM course c
UNION ALL
SELECT 'material', m.course_code, m.title,
       f.file_name || ' ' || coalesce(f.content_text, ''), m.material_id
FROM course_material m JOIN stored_file f ON f.file_id = m.file_id
UNION ALL
SELECT 'assignment', a.course_code, a.title, coalesce(a.description, ''), a.assignment_id
FROM assignment a;
