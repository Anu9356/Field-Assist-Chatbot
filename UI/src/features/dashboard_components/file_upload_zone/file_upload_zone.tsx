import React, { useCallback, useState, useEffect } from 'react';
import { useDropzone, type FileRejection } from 'react-dropzone';
import { UploadCloud, FileText, FileSpreadsheet, FileImage, CheckCircle, AlertCircle, X } from 'lucide-react';
import clsx from 'clsx';
import styles from './file_upload_zone.module.css';

interface FileUploadZoneProps {
  on_files_accepted: (files: File[]) => Promise<void>;
}

interface FileStatus {
  id: string;
  file: File;
  status: 'uploading' | 'success' | 'error';
  progress: number;
  errorMessage?: string;
}

/**
 * *
 *  * File Upload Zone functionality.
 *  * @param {any} { on_files_accepted } - The { on_files_accepted } parameter.
 *  * @returns {any} The computed result.
 */
export const FileUploadZone: React.FC<FileUploadZoneProps> = ({ on_files_accepted }) => {
  const [uploads, setUploads] = useState<FileStatus[]>([]);
  const [globalError, setGlobalError] = useState<string | null>(null);

  useEffect(() => {
    if (globalError) {
      const timer = setTimeout(() => setGlobalError(null), 3000);
      return () => clearTimeout(timer);
    }
  }, [globalError]);

  const onDrop = useCallback(async (acceptedFiles: File[], fileRejections: FileRejection[]) => {
    setGlobalError(null);

    if (fileRejections.length > 0) {
      const errors = fileRejections.map(r => `${r.file.name} (${r.errors[0].message})`).join(', ');
      setGlobalError(`Invalid files: ${errors}`);
    }

    if (acceptedFiles.length === 0) return;

    const newUploads: FileStatus[] = acceptedFiles.map(file => ({
      id: Math.random().toString(36).substr(2, 9),
      file,
      status: 'uploading',
      progress: 0
    }));

    setUploads(prev => [...newUploads, ...prev]);

    const progressInterval = setInterval(() => {
      setUploads(prev => prev.map(u => 
        (u.status === 'uploading' && u.progress < 90) 
          ? { ...u, progress: u.progress + Math.random() * 10 } 
          : u
      ));
    }, 200);

    try {
      await on_files_accepted(acceptedFiles);
      setUploads(prev => prev.map(u => 
        newUploads.find(n => n.id === u.id) 
          ? { ...u, status: 'success', progress: 100 } 
          : u
      ));
    } catch (error) {
      setUploads(prev => prev.map(u => 
        newUploads.find(n => n.id === u.id) 
          ? { ...u, status: 'error', progress: 0, errorMessage: 'Upload failed' } 
          : u
      ));
    } finally {
      clearInterval(progressInterval);
    }
  }, [on_files_accepted]);

  const { getRootProps, getInputProps, isDragActive, isDragReject } = useDropzone({
    onDrop,
    accept: {
      'application/pdf': ['.pdf'],
      'text/plain': ['.txt'],
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': ['.xlsx'],
      'image/png': ['.png'],
      'image/jpeg': ['.jpg', '.jpeg'],
    },
    maxSize: 20 * 1024 * 1024, // 20MB
  });

  const removeUpload = (id: string) => {
    setUploads(prev => prev.filter(u => u.id !== id));
  };

  return (
    <div className={styles.container}>
      <div 
        {...getRootProps()} 
        className={clsx(
          styles.dropZone,
          // Base Colors
          "border-gray-300 dark:border-gray-600 hover:border-blue-500 dark:hover:border-blue-400",
          // Active Drag State
          isDragActive && !isDragReject && "border-blue-500 bg-blue-50 dark:bg-blue-900/20",
          // Reject State
          isDragReject && "border-red-500 bg-red-50 dark:bg-red-900/20",
          isDragActive && styles.active
        )}
      >
        <input {...getInputProps()} />
        
        <div className={clsx(
          styles.iconWrapper, 
          isDragReject 
            ? "bg-red-100 text-red-500 dark:bg-red-900/50 dark:text-red-400" 
            : "bg-blue-100 text-blue-600 dark:bg-blue-900/50 dark:text-blue-400"
        )}>
          {isDragReject ? <AlertCircle size={32} /> : <UploadCloud size={32} />}
        </div>

        {isDragActive ? (
          <p className={clsx(styles.textMain, "text-gray-700 dark:text-gray-200")}>
            {isDragReject ? "File type not supported" : "Drop files to upload"}
          </p>
        ) : (
          <div>
            <p className={clsx(styles.textMain, "text-gray-700 dark:text-gray-200")}>Click to upload or drag and drop</p>
            <p className={clsx(styles.textSub, "text-gray-500 dark:text-gray-400")}>PDF, DOCX, XLSX, TXT, PNG, JPG (Max 20MB)</p>
          </div>
        )}
      </div>

      {/* Global Error Message */}
      {globalError && (
        <div className={clsx(
          styles.errorBanner,
          "bg-red-50 border-red-200 text-red-600 dark:bg-red-900/20 dark:border-red-800 dark:text-red-400"
        )}>
          <AlertCircle size={16} />
          <span>{globalError}</span>
        </div>
      )}

      {/* Upload List */}
      {uploads.length > 0 && (
        <div className={styles.uploadList}>
          {uploads.map((item) => (
            <div key={item.id} className={clsx(
              styles.uploadItem,
              "bg-white dark:bg-gray-800 border-gray-200 dark:border-gray-700 shadow-sm"
            )}>
              
              <div className={clsx(
                styles.fileIcon,
                "bg-gray-100 dark:bg-gray-700 text-gray-400 dark:text-gray-500"
              )}>
                {(() => {
                  const ext = item.file.name.split('.').pop()?.toLowerCase();
                  if (ext === 'xlsx') return <FileSpreadsheet size={20} className="text-green-600" />;
                  if (ext === 'docx') return <FileText size={20} className="text-blue-600" />;
                  if (ext === 'pdf')  return <FileText size={20} className="text-red-500" />;
                  if (['png','jpg','jpeg'].includes(ext ?? '')) return <FileImage size={20} className="text-purple-500" />;
                  return <FileText size={20} />;
                })()}
              </div>
              
              <div className={styles.infoArea}>
                <div className={styles.fileNameRow}>
                  <span className={clsx(styles.fileName, "text-gray-700 dark:text-gray-200")}>{item.file.name}</span>
                  <span className={clsx(
                    styles.percent,
                    item.status === 'uploading' && "text-blue-600 dark:text-blue-400",
                    item.status === 'success' && "text-green-600 dark:text-green-400",
                    item.status === 'error' && "text-red-600 dark:text-red-400"
                  )}>
                    {item.status === 'success' ? 'Completed' : 
                     item.status === 'error' ? 'Failed' : 
                     `${Math.round(item.progress)}%`}
                  </span>
                </div>
                
                {/* Progress Bar */}
                <div className={clsx(styles.progressTrack, "bg-gray-100 dark:bg-gray-700")}>
                  <div 
                    className={clsx(
                      styles.progressFill,
                      item.status === 'success' ? "bg-green-500" :
                      item.status === 'error' ? "bg-red-500" : "bg-blue-600"
                    )}
                    style={{ width: `${item.progress}%` }}
                  ></div>
                </div>
                
                {item.errorMessage && (
                  <p className="text-xs text-red-500 dark:text-red-400 mt-1">{item.errorMessage}</p>
                )}
              </div>

              {/* Status Icons */}
              {item.status === 'success' && <CheckCircle className={clsx(styles.successIcon, "text-green-500")} />}
              {item.status === 'error' && <AlertCircle className={clsx(styles.errorIcon, "text-red-500")} />}
              
              <button 
                onClick={() => removeUpload(item.id)} 
                className={clsx(
                  styles.removeBtn,
                  "text-gray-400 hover:text-gray-600 hover:bg-gray-100 dark:hover:text-gray-300 dark:hover:bg-gray-700"
                )}
              >
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};