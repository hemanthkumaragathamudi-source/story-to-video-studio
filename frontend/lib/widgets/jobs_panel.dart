import 'package:flutter/material.dart';

import '../models.dart';

class JobsPanel extends StatelessWidget {
  const JobsPanel({
    super.key,
    required this.jobs,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onCancel,
    required this.onRetry,
    required this.onRefresh,
  });

  final List<StudioJob> jobs;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final void Function(String jobId) onCancel;
  final void Function(String jobId) onRetry;
  final VoidCallback onRefresh;

  String _friendlyType(String raw) {
    switch (raw) {
      case 'generate_audio_batch':
        return 'Batch Audio';
      case 'generate_keyframes_batch':
        return 'Batch Keyframes';
      case 'render_scenes_batch':
        return 'Batch Render';
      case 'render_episode':
        return 'Build Episode';
      case 'render_scene':
        return 'Render Scene';
      case 'export_video':
        return 'Export Video';
      default:
        return raw;
    }
  }

  @override
  Widget build(BuildContext context) {
    final activeCount = jobs.where((j) => j.isActive).length;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: surfaceColor,
        border: Border.all(color: borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 8,
            runSpacing: 6,
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Wrap(
                spacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: <Widget>[
                  Icon(Icons.work_outline, size: 16, color: secondaryColor),
                  Text(
                    'BACKGROUND JOBS',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 1.2,
                      color: secondaryColor,
                    ),
                  ),
                  Text(
                    activeCount > 0
                        ? '$activeCount active'
                        : '${jobs.length} recorded',
                    style: TextStyle(
                      fontSize: 11,
                      fontFamily: 'monospace',
                      color: mutedColor,
                    ),
                  ),
                ],
              ),
              IconButton(
                tooltip: 'Refresh jobs',
                onPressed: onRefresh,
                icon: const Icon(Icons.refresh, size: 16),
                color: secondaryColor,
                visualDensity: VisualDensity.compact,
              ),
            ],
          ),
          if (jobs.isEmpty) ...<Widget>[
            const SizedBox(height: 6),
            Text(
              'No background jobs yet. Use batch actions or Build Full Episode to queue work.',
              style: TextStyle(fontSize: 12, color: mutedColor),
            ),
          ] else ...<Widget>[
            const SizedBox(height: 8),
            for (final job in jobs.take(6)) ...<Widget>[
              Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: subtleColor,
                  border: Border.all(color: borderColor),
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: <Widget>[
                    Wrap(
                      spacing: 8,
                      runSpacing: 6,
                      alignment: WrapAlignment.spaceBetween,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: <Widget>[
                        Wrap(
                          spacing: 8,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: <Widget>[
                            Text(
                              _friendlyType(job.jobType),
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                color: inkColor,
                              ),
                            ),
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 6,
                                vertical: 2,
                              ),
                              decoration: BoxDecoration(
                                border: Border.all(color: borderColor),
                                borderRadius: BorderRadius.circular(4),
                              ),
                              child: Text(
                                job.status.toUpperCase(),
                                style: TextStyle(
                                  fontSize: 10,
                                  fontWeight: FontWeight.w700,
                                  fontFamily: 'monospace',
                                  color: inkColor,
                                ),
                              ),
                            ),
                            if (job.retryCount > 0)
                              Text(
                                'retry #${job.retryCount}',
                                style: TextStyle(
                                  fontSize: 10,
                                  fontFamily: 'monospace',
                                  color: mutedColor,
                                ),
                              ),
                          ],
                        ),
                        Wrap(
                          spacing: 6,
                          children: <Widget>[
                            if (job.isActive)
                              OutlinedButton(
                                onPressed: job.cancelRequested
                                    ? null
                                    : () => onCancel(job.jobId),
                                child: Text(
                                  job.cancelRequested ? 'Cancelling...' : 'Cancel',
                                ),
                              ),
                            if (job.canRetry)
                              OutlinedButton(
                                onPressed: () => onRetry(job.jobId),
                                child: const Text('Retry'),
                              ),
                          ],
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '${job.currentStep} (${job.progressCurrent}/${job.progressTotal} · ${job.progressPercent}%)',
                      style: TextStyle(
                        fontSize: 11,
                        fontFamily: 'monospace',
                        color: secondaryColor,
                      ),
                    ),
                    if (job.isActive) ...<Widget>[
                      const SizedBox(height: 6),
                      LinearProgressIndicator(
                        value: job.progressTotal > 0
                            ? job.progressCurrent / job.progressTotal
                            : null,
                        minHeight: 3,
                        color: inkColor,
                        backgroundColor: surfaceColor,
                      ),
                    ],
                    if (job.errorMessage != null) ...<Widget>[
                      const SizedBox(height: 4),
                      SelectableText(
                        job.errorMessage!,
                        style: TextStyle(fontSize: 11, color: inkColor),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ],
        ],
      ),
    );
  }
}
