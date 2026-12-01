class VideoItem {
  final String id;
  final String topic;
  final String title;
  final String language;
  final String status; // queued, processing, completed, failed
  final int progress;
  final String videoUrl;
  final double durationSeconds;
  final String? errorMessage;
  final String createdAt;

  const VideoItem({
    required this.id,
    required this.topic,
    required this.title,
    required this.language,
    required this.status,
    required this.progress,
    required this.videoUrl,
    required this.durationSeconds,
    this.errorMessage,
    required this.createdAt,
  });

  bool get isDone => status == 'completed';
  bool get isFailed => status == 'failed';
  bool get isActive => status == 'queued' || status == 'processing';

  factory VideoItem.fromJson(Map<String, dynamic> json) {
    return VideoItem(
      id: (json['id'] ?? json['job_id'] ?? '').toString(),
      topic: json['topic']?.toString() ?? '',
      title: json['title']?.toString() ?? 'Net.ai Video',
      language: json['language']?.toString() ?? 'en',
      status: json['status']?.toString() ?? 'completed',
      progress: (json['progress'] as num?)?.toInt() ?? 100,
      videoUrl: json['video_url']?.toString() ?? '',
      durationSeconds: (json['duration_seconds'] as num?)?.toDouble() ?? 0.0,
      errorMessage: json['error_message']?.toString(),
      createdAt: json['created_at']?.toString() ?? '',
    );
  }
}
