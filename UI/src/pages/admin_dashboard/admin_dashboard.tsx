import { useEffect, useState, useRef } from 'react';
import clsx from 'clsx';
import { FileUploadZone } from '../../features/dashboard_components/file_upload_zone/file_upload_zone';
import { DocumentList } from '../../features/dashboard_components/document_list/document_list';
import { useAuth } from '../../context/auth_context';
import { api } from '../../services/api';
import type { Document } from '../../types/index';
import { Toast, type ToastType } from '../../components/ui/toast/toast';
import styles from './admin_dashboard.module.css';

export const AdminDashboard = () => {
  const { logout, user } = useAuth();
  const [documents, setDocuments] = useState<Document[]>([]);
  const [toast, setToast] = useState<{msg: string, type: ToastType} | null>(null);
  
  // Ref for Auto-Scroll
  const listTopRef = useRef<HTMLDivElement>(null);

  useEffect(() => { loadDocs(); }, []);

  const loadDocs = () => {
    api.getDocuments().then(setDocuments).catch(console.error);
  };

  const handleNewFiles = async (files: File[]) => {
    try {
      const uploadedDocs = await api.uploadFiles(files);
      setDocuments(prev => [...uploadedDocs, ...prev]);
      setToast({ msg: "Upload successful", type: 'success' });
      
      // Auto-scroll to top of list to see new file
      if (listTopRef.current) {
        listTopRef.current.scrollIntoView({ behavior: 'smooth' });
      }
    } catch (e) {
      setToast({ msg: "Upload failed", type: 'error' });
      throw e;
    }
  };

  const handleDelete = async (id: string) => {
    if (!confirm("Delete this document?")) return;
    try {
      setDocuments(prev => prev.filter(d => d.id !== id));
      await api.deleteDocument(id);
      setToast({ msg: "Document deleted", type: 'info' });
    } catch (e) {
      loadDocs();
      setToast({ msg: "Delete failed", type: 'error' });
    }
  };

  const handleUpdate = async (id: string, updates: Partial<Document>) => {
    try {
      setDocuments(prev => prev.map(d => d.id === id ? { ...d, ...updates } : d));
      await api.updateDocument(id, updates);
      setToast({ msg: "Metadata saved", type: 'success' });
    } catch (e) {
      loadDocs();
      setToast({ msg: "Update failed", type: 'error' });
    }
  };

  return (
    <div className={clsx(styles.container, "bg-gray-50 dark:bg-gray-900 transition-colors duration-300")}>
      {toast && <Toast message={toast.msg} type={toast.type} onClose={() => setToast(null)} />}
      
      <header className={clsx(styles.header, "bg-white dark:bg-gray-800 border-gray-200 dark:border-gray-700")}>
        <div>
          <h1 className={clsx(styles.title, "text-gray-900 dark:text-white")}>Knowledge Base</h1>
          <p className={clsx(styles.subtitle, "text-gray-500 dark:text-gray-400")}>Manage equipment manuals and safety guides.</p>
        </div>
        <div className={styles.userControls}>
          <span className={clsx(styles.userName, "text-gray-700 dark:text-gray-200")}>Admin: {user?.name}</span>
          <button 
            onClick={logout} 
            className={clsx(styles.logoutBtn, "bg-red-50 hover:bg-red-100 text-red-600 dark:bg-red-900/20 dark:hover:bg-red-900/30 dark:text-red-400")}
          >
            Logout
          </button>
        </div>
      </header>

      <div className={styles.gridLayout}>
        <div className={clsx(styles.leftColumn)}>
          <div className={clsx(
            styles.card, 
            styles.cardPadding, 
            "bg-white dark:bg-gray-800 shadow-sm border border-gray-200 dark:border-gray-700"
          )}>
            <h2 className={clsx(styles.sectionTitle, "text-gray-800 dark:text-white")}>Upload Documents</h2>
            <FileUploadZone on_files_accepted={handleNewFiles} />
          </div>
        </div>

        <div className={clsx(styles.rightColumn)}>
          <div ref={listTopRef} /> 
          
          <div className={clsx(
            styles.card, 
            styles.cardPadding,
            "bg-white dark:bg-gray-800 shadow-sm border border-gray-200 dark:border-gray-700"
          )}>
            <h2 className={clsx(styles.sectionTitle, "text-gray-800 dark:text-white")}>Document Library</h2>
            
            <DocumentList 
              documents={documents} 
              onDelete={handleDelete}
              onUpdate={handleUpdate}
            />
            
          </div>
        </div>
      </div>
    </div>
  );
};