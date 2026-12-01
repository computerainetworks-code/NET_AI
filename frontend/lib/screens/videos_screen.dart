import 'package:flutter/material.dart';
import 'package:media_kit/media_kit.dart';
import 'package:media_kit_video/media_kit_video.dart';
import 'package:provider/provider.dart';

import '../models/video_item.dart';
import '../providers/app_state.dart';

class VideosScreen extends StatefulWidget {
  const VideosScreen({super.key});

  @override
  State<VideosScreen> createState() => _VideosScreenState();
}

class _VideosScreenState extends State<VideosScreen> {
  final TextEditingController _topicCtrl =
      TextEditingController(text: 'TCP Sliding Window & Go-Back-N');
  late final Player _player;
  late final VideoController _videoController;
  VideoItem? _playingItem;

  @override
  void initState() {
    super.initState();
    _player = Player();
    _videoController = VideoController(_player);
  }

  @override
  void dispose() {
    _topicCtrl.dispose();
    _player.dispose();
    super.dispose();
  }

  Future<void> _playVideo(AppState state, VideoItem item) async {
    if (item.videoUrl.isEmpty) return;
    final fullUrl = state.api.resolveUrl(item.videoUrl);
    setState(() => _playingItem = item);
    await _player.open(Media(fullUrl));
  }

  Future<void> _generate(AppState state) async {
    final topic = _topicCtrl.text.trim();
    if (topic.isEmpty || state.isGeneratingVideo) return;
    await state.startVideoJob(topic);
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final scheme = Theme.of(context).colorScheme;
    final activeJob = state.activeVideoJob;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Educational Videos'),
        actions: [
          IconButton(
            tooltip: 'Refresh list',
            icon: const Icon(Icons.refresh),
            onPressed: state.isLoadingVideos ? null : state.refreshVideos,
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Generate Cloud Micro-Video',
                      style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: 10),
                  TextField(
                    controller: _topicCtrl,
                    decoration: const InputDecoration(
                      labelText: 'NES 312 Topic',
                      hintText: 'e.g., Dijkstra Link-State Routing',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed:
                        state.isGeneratingVideo ? null : () => _generate(state),
                    icon: state.isGeneratingVideo
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.movie_creation_outlined),
                    label: Text(state.isGeneratingVideo
                        ? 'Job Running in Cloud...'
                        : 'Queue Video Job'),
                  ),
                  if (activeJob != null && activeJob.isActive) ...[
                    const SizedBox(height: 12),
                    LinearProgressIndicator(value: activeJob.progress / 100.0),
                    const SizedBox(height: 6),
                    Text(
                      'Status: ${activeJob.status.toUpperCase()} (${activeJob.progress}%) — polling cloud worker...',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ],
              ),
            ),
          ),
          if (state.videoError != null)
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Card(
                color: scheme.errorContainer,
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Text(state.videoError!,
                      style: TextStyle(color: scheme.onErrorContainer)),
                ),
              ),
            ),
          if (_playingItem != null) ...[
            const SizedBox(height: 16),
            Card(
              clipBehavior: Clip.antiAlias,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  AspectRatio(
                    aspectRatio: 16 / 9,
                    child: Video(controller: _videoController),
                  ),
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            _playingItem!.title,
                            style: Theme.of(context).textTheme.titleSmall,
                          ),
                        ),
                        TextButton.icon(
                          onPressed: () async {
                            await _player.stop();
                            setState(() => _playingItem = null);
                          },
                          icon: const Icon(Icons.close),
                          label: const Text('Close'),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
          const SizedBox(height: 16),
          Text('Your Cloud Video Library (${state.videos.length})',
              style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          if (state.isLoadingVideos)
            const Center(
              child: Padding(
                padding: EdgeInsets.all(24),
                child: CircularProgressIndicator(),
              ),
            )
          else if (state.videos.isEmpty)
            const Card(
              child: Padding(
                padding: EdgeInsets.all(20),
                child: Text(
                    'No videos generated yet. Enter a topic above and tap Queue Video Job!'),
              ),
            )
          else
            for (final v in state.videos)
              Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  leading: CircleAvatar(
                    child: Icon(
                      v.isDone
                          ? Icons.play_arrow
                          : (v.isFailed ? Icons.error_outline : Icons.hourglass_top),
                    ),
                  ),
                  title: Text(v.title),
                  subtitle: Text(
                    v.isDone
                        ? '${v.topic} • ${v.durationSeconds.toStringAsFixed(1)}s • ${v.language.toUpperCase()}'
                        : (v.isFailed
                            ? 'Failed: ${v.errorMessage ?? "Unknown error"}'
                            : '${v.status.toUpperCase()} (${v.progress}%)'),
                  ),
                  trailing: v.isDone
                      ? FilledButton.tonal(
                          onPressed: () => _playVideo(state, v),
                          child: const Text('Play'),
                        )
                      : null,
                ),
              ),
        ],
      ),
    );
  }
}
