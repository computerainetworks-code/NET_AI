class SourceCitation {
  final String source;
  final String page;

  const SourceCitation({required this.source, required this.page});

  factory SourceCitation.fromJson(Map<String, dynamic> json) {
    return SourceCitation(
      source: json['source']?.toString() ?? 'Unknown',
      page: json['page']?.toString() ?? 'N/A',
    );
  }
}

class ChatMessage {
  final String id;
  final String role; // 'user' or 'assistant'
  final String content;
  final List<SourceCitation> sources;
  final List<String> imageUrls;
  final List<String> videoUrls;
  final DateTime timestamp;
  final bool isError;
  final bool cached;

  ChatMessage({
    required this.id,
    required this.role,
    required this.content,
    this.sources = const [],
    this.imageUrls = const [],
    this.videoUrls = const [],
    DateTime? timestamp,
    this.isError = false,
    this.cached = false,
  }) : timestamp = timestamp ?? DateTime.now();

  ChatMessage copyWith({
    String? content,
    List<SourceCitation>? sources,
    List<String>? imageUrls,
    List<String>? videoUrls,
    bool? isError,
    bool? cached,
  }) {
    return ChatMessage(
      id: id,
      role: role,
      content: content ?? this.content,
      sources: sources ?? this.sources,
      imageUrls: imageUrls ?? this.imageUrls,
      videoUrls: videoUrls ?? this.videoUrls,
      timestamp: timestamp,
      isError: isError ?? this.isError,
      cached: cached ?? this.cached,
    );
  }

  factory ChatMessage.fromServerJson(Map<String, dynamic> json) {
    return ChatMessage(
      id: json['id']?.toString() ?? DateTime.now().microsecondsSinceEpoch.toString(),
      role: json['role']?.toString() ?? 'assistant',
      content: json['content']?.toString() ?? '',
      sources: (json['sources_json'] as List<dynamic>? ?? [])
          .map((e) => SourceCitation.fromJson(e as Map<String, dynamic>))
          .toList(),
      imageUrls: (json['image_urls_json'] as List<dynamic>? ?? [])
          .map((e) => e.toString())
          .toList(),
      videoUrls: (json['video_urls_json'] as List<dynamic>? ?? [])
          .map((e) => e.toString())
          .toList(),
    );
  }

  Map<String, String> toHistoryTurn() => {
        'role': role,
        'content': content,
      };
}
