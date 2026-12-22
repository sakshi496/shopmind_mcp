-- =============================================================================
-- OPTIONAL clean-up. Run only if you want to remove what the old RAG design used.
--
-- The chatbot no longer reads PDFs, embeddings or the vector database, so these
-- are unused. Leaving them in place is harmless. This is permanent.
-- =============================================================================
drop function if exists public.match_document_chunks cascade;
drop function if exists public.replace_document_chunks cascade;
drop table if exists public.document_chunks cascade;
drop table if exists public.documents cascade;
-- The private "knowledge-documents" storage bucket can be deleted in the Supabase dashboard (Storage).
