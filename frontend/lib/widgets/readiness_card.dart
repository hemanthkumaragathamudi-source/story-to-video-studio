import 'package:flutter/material.dart';

import '../models.dart';

class ReadinessCard extends StatelessWidget {
  const ReadinessCard({
    super.key,
    required this.readiness,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onRefresh,
  });

  final ProjectReadiness? readiness;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final VoidCallback onRefresh;

  @override
  Widget build(BuildContext context) {
    final data = readiness;
    return Container(
      padding: const EdgeInsets.all(14),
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
                  Icon(
                    data != null && data.canExport
                        ? Icons.fact_check_outlined
                        : Icons.warning_amber_outlined,
                    size: 15,
                    color: inkColor,
                  ),
                  Text(
                    'EXPORT READINESS',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      letterSpacing: 1.1,
                      color: secondaryColor,
                    ),
                  ),
                  if (data != null)
                    Text(
                      '${data.readyClips}/${data.totalScenes} ready'
                      ' · ${data.staleClips} outdated'
                      ' · ${data.missingAssetsCount} missing'
                      '${data.failedJobsCount > 0 ? ' · ${data.failedJobsCount} failed job(s)' : ''}',
                      style: TextStyle(
                        fontSize: 11,
                        fontFamily: 'monospace',
                        color: mutedColor,
                      ),
                    ),
                ],
              ),
              IconButton(
                tooltip: 'Refresh readiness check',
                onPressed: onRefresh,
                icon: const Icon(Icons.refresh, size: 15),
                color: secondaryColor,
                visualDensity: VisualDensity.compact,
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(minWidth: 28, minHeight: 28),
              ),
            ],
          ),
          if (data != null && data.blockers.isNotEmpty) ...<Widget>[
            const SizedBox(height: 6),
            for (final blocker in data.blockers)
              Text(
                '• Blocker: $blocker',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  color: inkColor,
                ),
              ),
          ],
          if (data != null && data.warnings.isNotEmpty) ...<Widget>[
            const SizedBox(height: 6),
            for (final warning in data.warnings.take(6))
              Text(
                '• $warning',
                style: TextStyle(fontSize: 11, color: secondaryColor),
              ),
            if (data.warnings.length > 6)
              Text(
                '• (+${data.warnings.length - 6} more warning(s))',
                style: TextStyle(fontSize: 11, color: mutedColor),
              ),
          ],
        ],
      ),
    );
  }
}
