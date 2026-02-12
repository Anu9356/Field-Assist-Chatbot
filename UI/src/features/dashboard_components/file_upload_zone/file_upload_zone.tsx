import React, { useCallback, useState, useEffect } from 'react';
import { useDropzone, type FileRejection } from 'react-dropzone';
import { UploadCloud, FileText, CheckCircle, AlertCircle, X } from 'lucide-react';
import clsx from 'clsx';
import styles from './file_upload_zone.module.css'; // <--- IMPORT MODULE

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

export const FileUploadZone: React.FC<FileUploadZoneProps> = ({ on_files_accepted }) => {
  const [uploads, setUploads] = useState<FileStatus[]>([]);
  const [globalError, setGlobalError] = useState<string | null>(null);

  // Clear global error after 3 seconds
  useEffect(() => {
    if (globalError) {
      const timer = setTimeout(() => setGlobalError(null), 3000);
      return () => clearTimeout(timer);
    }
  }, [globalError]);

  const onDrop = useCallback(async (acceptedFiles: File[], fileRejections: FileRejection[]) => {
    setGlobalError(null);

    // Handle Rejected Files
    if (fileRejections.length > 0) {
      const errors = fileRejections.map(r => `${r.file.name} (${r.errors[0].message})`).join(', ');
      setGlobalError(`Invalid files: ${errors}`);
    }

    if (acceptedFiles.length === 0) return;

    // 1. Initialize Uploads
    const newUploads: FileStatus[] = acceptedFiles.map(file => ({
      id: Math.random().toString(36).substr(2, 9),
      file,
      status: 'uploading',
      progress: 0
    }));

    setUploads(prev => [...newUploads, ...prev]);

    // 2. Simulate Progress
    const progressInterval = setInterval(() => {
      setUploads(prev => prev.map(u => 
        (u.status === 'uploading' && u.progress < 90) 
          ? { ...u, progress: u.progress + Math.random() * 10 } 
          : u
      ));
    }, 200);

    try {
      // 3. API Call
      await on_files_accepted(acceptedFiles);

      // 4. Success State
      setUploads(prev => prev.map(u => 
        newUploads.find(n => n.id === u.id) 
          ? { ...u, status: 'success', progress: 100 } 
          : u
      ));

    } catch (error) {
      // 5. Error State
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
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx']
    },
    maxSize: 10 * 1024 * 1024, // 10MB
  });

  const removeUpload = (id: string) => {
    setUploads(prev => prev.filter(u => u.id !== id));
  };

  return (
    <div className={styles.container}>
      
      {/* 1. Drag & Drop Zone */}
      <div 
        {...getRootProps()} 
        className={clsx(
          styles.dropZone,
          isDragActive && !isDragReject && styles.active,
          isDragReject && styles.reject
        )}
      >
        <input {...getInputProps()} />
        
        <div className={clsx(styles.iconWrapper, isDragReject ? styles.iconReject : styles.iconDefault)}>
          {isDragReject ? <AlertCircle size={32} /> : <UploadCloud size={32} />}
        </div>

        {isDragActive ? (
          <p className={styles.textMain}>
            {isDragReject ? "File type not supported" : "Drop files to upload"}
          </p>
        ) : (
          <div>
            <p className={styles.textMain}>Click to upload or drag and drop</p>
            <p className={styles.textSub}>PDF, DOCX, TXT (Max 10MB)</p>
          </div>
        )}
      </div>

      {/* Global Error Message */}
      {globalError && (
        <div className={styles.errorBanner}>
          <AlertCircle size={16} />
          <span>{globalError}</span>
        </div>
      )}

      {/* 2. Upload List */}
      {uploads.length > 0 && (
        <div className={styles.uploadList}>
          {uploads.map((item) => (
            <div key={item.id} className={styles.uploadItem}>
              
              <div className={styles.fileIcon}>
                <FileText size={20} />
              </div>
              
              <div className={styles.infoArea}>
                <div className={styles.fileNameRow}>
                  <span className={styles.fileName}>{item.file.name}</span>
                  <span className={clsx(
                    styles.percent,
                    item.status === 'uploading' && styles.percentUploading,
                    item.status === 'success' && styles.percentSuccess,
                    item.status === 'error' && styles.percentError
                  )}>
                    {item.status === 'success' ? 'Completed' : 
                     item.status === 'error' ? 'Failed' : 
                     `${Math.round(item.progress)}%`}
                  </span>
                </div>
                
                {/* Progress Bar */}
                <div className={styles.progressTrack}>
                  <div 
                    className={clsx(
                      styles.progressFill,
                      item.status === 'success' ? styles.fillGreen :
                      item.status === 'error' ? styles.fillRed : styles.fillBlue
                    )}
                    style={{ width: `${item.progress}%` }}
                  ></div>
                </div>
                
                {item.errorMessage && (
                  <p className="text-xs text-red-500 mt-1">{item.errorMessage}</p>
                )}
              </div>

              {/* Status Icons */}
              {item.status === 'success' && <CheckCircle className={styles.successIcon} />}
              {item.status === 'error' && <AlertCircle className={styles.errorIcon} />}
              
              <button onClick={() => removeUpload(item.id)} className={styles.removeBtn}>
                <X size={16} />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};