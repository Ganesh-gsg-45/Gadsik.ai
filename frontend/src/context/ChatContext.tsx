import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from 'react';
import { api } from '../api/client';
import type { Conversation, Document, Message, StudyMode } from '../types';
import { useAuth } from './AuthContext';

interface ChatContextType {
  conversations: Conversation[];
  currentConversationId: string | null;
  currentConversation: Conversation | null;
  messages: Message[];
  documents: Document[];
  activeDocument: Document | null;
  selectedDocuments: Document[];
  studyMode: StudyMode;
  setStudyMode: (mode: StudyMode) => void;
  isGenerating: boolean;
  isUploading: boolean;
  searchQuery: string;
  backendHealthy: boolean;
  setSearchQuery: (query: string) => void;
  selectConversation: (id: string) => Promise<void>;
  newChat: () => void;
  sendMessage: (content: string) => Promise<void>;
  renameConversation: (id: string, title: string) => Promise<void>;
  deleteConversation: (id: string) => Promise<void>;
  uploadDocument: (file: File) => Promise<Document | null>;
  setActiveDocument: (doc: Document | null) => void;
  toggleDocumentSelection: (doc: Document) => void;
  refreshConversations: () => Promise<void>;
}

const MAX_SELECTED_DOCS = 5;

const ChatContext = createContext<ChatContextType | undefined>(undefined);

export const ChatProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { token } = useAuth();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentConversationId, setCurrentConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [selectedDocuments, setSelectedDocuments] = useState<Document[]>([]);
  const [studyMode, setStudyMode] = useState<StudyMode>('normal');
  const [activeDocument, setActiveDocumentState] = useState<Document | null>(null);
  const [isGenerating, setIsGenerating] = useState<boolean>(false);

  const setActiveDocument = useCallback((doc: Document | null) => {
    setActiveDocumentState(doc);
    if (!doc) {
      setSelectedDocuments([]);
    } else {
      setSelectedDocuments((prev) => {
        if (prev.some((d) => d.id === doc.id)) return prev;
        return [doc, ...prev].slice(0, MAX_SELECTED_DOCS);
      });
    }
  }, []);

  const toggleDocumentSelection = useCallback((doc: Document) => {
    setSelectedDocuments((prev) => {
      const exists = prev.some((d) => d.id === doc.id);
      const next = exists
        ? prev.filter((d) => d.id !== doc.id)
        : prev.length >= MAX_SELECTED_DOCS
        ? prev
        : [...prev, doc];
      setActiveDocumentState(next[0] || null);
      return next;
    });
  }, []);
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [backendHealthy, setBackendHealthy] = useState<boolean>(false);

  // Must be defined before the ref that uses it
  type ReturnJSInterval = ReturnType<typeof setInterval>;

  // Synchronization refs to eliminate race conditions & leaks
  const activeConversationIdRef = useRef<string | null>(null);
  activeConversationIdRef.current = currentConversationId;
  const selectRequestIdRef = useRef<number>(0);
  const pollingIntervalsRef = useRef<Map<string, ReturnJSInterval>>(new Map());

  // Cleanup polling intervals on unmount
  useEffect(() => {
    return () => {
      pollingIntervalsRef.current.forEach((intervalId) => clearInterval(intervalId));
      pollingIntervalsRef.current.clear();
    };
  }, []);

  // Check health periodically
  useEffect(() => {
    const check = async () => {
      try {
        await api.checkHealth();
        setBackendHealthy(true);
      } catch {
        setBackendHealthy(false);
      }
    };
    check();
    const interval = setInterval(check, 15000);
    return () => clearInterval(interval);
  }, []);

  const refreshConversations = useCallback(async () => {
    if (!token) return;
    try {
      const list = await api.listConversations(token);
      setConversations(list);
    } catch (err) {
      console.error('Failed to load conversations:', err);
    }
  }, [token]);

  useEffect(() => {
    if (token) {
      refreshConversations();
    } else {
      setConversations([]);
      setMessages([]);
      setDocuments([]);
      setActiveDocument(null);
      setCurrentConversationId(null);
    }
  }, [token, refreshConversations]);

  const selectConversation = async (id: string) => {
    if (!token) return;
    setCurrentConversationId(id);
    const requestId = ++selectRequestIdRef.current;

    try {
      const [fetchedMessages, fetchedDocs] = await Promise.all([
        api.listMessages(token, id),
        api.listDocuments(token, id),
      ]);

      // Guard against out-of-order resolution if user quickly switched chats
      if (selectRequestIdRef.current !== requestId) return;

      setMessages(fetchedMessages);
      setDocuments(fetchedDocs);
      // Prefer already-ready documents; fall back to processing so the chip
      // still shows while the pipeline finishes.
      const readyDocs = fetchedDocs.filter((d) => d.status === 'ready');
      const fallbackDoc =
        readyDocs[0] ||
        fetchedDocs.find((d) => d.status === 'processing') ||
        fetchedDocs[0] ||
        null;
      setSelectedDocuments(readyDocs.length > 0 ? readyDocs.slice(0, MAX_SELECTED_DOCS) : fallbackDoc ? [fallbackDoc] : []);
      setActiveDocumentState(fallbackDoc);
    } catch (err) {
      if (selectRequestIdRef.current === requestId) {
        console.error('Failed to load conversation details:', err);
      }
    }
  };

  const newChat = () => {
    setCurrentConversationId(null);
    setMessages([]);
    setDocuments([]);
    setActiveDocument(null);
  };

  const renameConversation = async (id: string, title: string) => {
    if (!token) return;
    try {
      const updated = await api.updateConversation(token, id, title);
      setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)));
    } catch (err) {
      console.error('Failed to rename conversation:', err);
      throw err;
    }
  };

  const deleteConversation = async (id: string) => {
    if (!token) return;
    try {
      await api.deleteConversation(token, id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeConversationIdRef.current === id) {
        newChat();
      }
    } catch (err) {
      console.error('Failed to delete conversation:', err);
      throw err;
    }
  };

  const pollDocumentStatus = async (documentId: string) => {
    if (!token) return;
    const maxAttempts = 150;
    let attempts = 0;

    // Clear any existing polling interval for this document
    if (pollingIntervalsRef.current.has(documentId)) {
      clearInterval(pollingIntervalsRef.current.get(documentId)!);
      pollingIntervalsRef.current.delete(documentId);
    }

    const interval = setInterval(async () => {
      attempts += 1;
      try {
        const doc = await api.getDocument(token, documentId);
        // Guard against cross-conversation leakage (F3): only update UI state
        // when the user is still viewing the document's own conversation.
        const sameConversation =
          !doc.conversation_id || doc.conversation_id === activeConversationIdRef.current;

        if (sameConversation) {
          setDocuments((prev) => prev.map((d) => (d.id === documentId ? doc : d)));
        }

        if (doc.status === 'ready' || doc.status === 'failed' || attempts >= maxAttempts) {
          clearInterval(interval);
          pollingIntervalsRef.current.delete(documentId);
          if (doc.status === 'ready' && sameConversation) {
            setSelectedDocuments((prev) => {
              if (prev.some((d) => d.id === doc.id)) {
                return prev.map((d) => (d.id === doc.id ? doc : d));
              }
              return prev.length >= MAX_SELECTED_DOCS ? prev : [...prev, doc];
            });
            setActiveDocumentState((curr) => curr || doc);
          }
        }
      } catch (err) {
        console.error('Polling document error:', err);
        clearInterval(interval);
        pollingIntervalsRef.current.delete(documentId);
      }
    }, 2000);

    pollingIntervalsRef.current.set(documentId, interval);
  };

  const uploadDocument = async (file: File): Promise<Document | null> => {
    if (!token) return null;
    setIsUploading(true);
    try {
      let convId = currentConversationId;

      // If in new chat, create a conversation first
      if (!convId) {
        const title = `Doc: ${file.name.replace('.pdf', '')}`;
        const newConv = await api.createConversation(token, title);
        convId = newConv.id;
        setCurrentConversationId(convId);
        setConversations((prev) => [newConv, ...prev]);
      }

      const uploadedDoc = await api.uploadDocument(token, convId, file);
      setDocuments((prev) => [uploadedDoc, ...prev]);
      setActiveDocument(uploadedDoc);

      // Start polling for background chunking & embedding completion
      pollDocumentStatus(uploadedDoc.id);

      return uploadedDoc;
    } catch (err) {
      console.error('Upload document failed:', err);
      throw err;
    } finally {
      setIsUploading(false);
    }
  };

  const sendMessage = async (content: string) => {
    if (!token || !content.trim()) return;

    let convId = currentConversationId;
    setIsGenerating(true);

    try {
      // Create conversation if starting fresh
      if (!convId) {
        const title = content.length > 30 ? `${content.slice(0, 30)}...` : content;
        const newConv = await api.createConversation(token, title);
        convId = newConv.id;
        setCurrentConversationId(convId);
        // Also update the ref immediately so the guard below sees the correct id
        activeConversationIdRef.current = convId;
        setConversations((prev) => [newConv, ...prev]);
      }

      // Snapshot the conversation we are sending to — used to guard stale updates
      const sentToConvId = convId;

      // Optimistic user message
      const optimisticMsg: Message = {
        id: `temp-${Date.now()}`,
        conversation_id: convId,
        role: 'user',
        content,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimisticMsg]);

      // Send only READY documents so a still-processing or failed PDF never
      // blocks chat with HTTP 400 ("Document is not ready yet").
      const readySelectedIds = selectedDocuments
        .filter((d) => d.status === 'ready')
        .map((d) => d.id);
      const fallbackSingleId =
        readySelectedIds.length === 0 && activeDocument?.status === 'ready'
          ? activeDocument.id
          : null;

      // Call API
      const assistantMsg = await api.sendMessage(
        token,
        convId,
        content,
        fallbackSingleId,
        readySelectedIds.length > 0 ? readySelectedIds : null,
        studyMode
      );

      // Only update messages if user is still viewing the same conversation.
      // Use sentToConvId (captured before await) instead of the ref so that
      // a new-chat flow where the ref was just set still passes this check.
      if (activeConversationIdRef.current === sentToConvId) {
        setMessages((prev) => {
          const filtered = prev.filter((m) => m.id !== optimisticMsg.id);
          return [...filtered, optimisticMsg, assistantMsg];
        });
      }

      // Refresh conversations list to update order/updated_at
      refreshConversations();
    } catch (err: any) {
      console.error('Send message failed:', err);
      if (activeConversationIdRef.current === convId) {
        const errorMsg: Message = {
          id: `err-${Date.now()}`,
          conversation_id: convId || 'error',
          role: 'assistant',
          content: `⚠️ **Error:** ${err.message || 'Something went wrong while processing your query. Please check your network or try again.'}`,
          created_at: new Date().toISOString(),
        };
        setMessages((prev) => [...prev, errorMsg]);
      }
    } finally {
      setIsGenerating(false);
    }
  };

  const currentConversation = conversations.find((c) => c.id === currentConversationId) || null;

  return (
    <ChatContext.Provider
      value={{
        conversations,
        currentConversationId,
        currentConversation,
        messages,
        documents,
        activeDocument,
        selectedDocuments,
        studyMode,
        setStudyMode,
        isGenerating,
        isUploading,
        searchQuery,
        backendHealthy,
        setSearchQuery,
        selectConversation,
        newChat,
        sendMessage,
        renameConversation,
        deleteConversation,
        uploadDocument,
        setActiveDocument,
        toggleDocumentSelection,
        refreshConversations,
      }}
    >
      {children}
    </ChatContext.Provider>
  );
};

export const useChat = () => {
  const context = useContext(ChatContext);
  if (!context) throw new Error('useChat must be used within a ChatProvider');
  return context;
};
