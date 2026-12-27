import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api_client.dart';
import '../models.dart';

class ProductionModeBar extends StatefulWidget {
  const ProductionModeBar({
    super.key,
    required this.api,
    required this.project,
    required this.surfaceColor,
    required this.subtleColor,
    required this.borderColor,
    required this.inkColor,
    required this.secondaryColor,
    required this.mutedColor,
    required this.onProjectUpdated,
  });

  final StudioApiClient api;
  final StudioProject project;
  final Color surfaceColor;
  final Color subtleColor;
  final Color borderColor;
  final Color inkColor;
  final Color secondaryColor;
  final Color mutedColor;
  final ValueChanged<StudioProject> onProjectUpdated;

  @override
  State<ProductionModeBar> createState() => _ProductionModeBarState();
}

class _ProductionModeBarState extends State<ProductionModeBar> {
  bool _busy = false;
  String? _error;
  RenderEstimate? _estimate;
  UsageSummary? _usage;

  @override
  void initState() {
    super.initState();
    _loadMetrics();
  }

  @override
  void didUpdateWidget(covariant ProductionModeBar oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.project.id != widget.project.id ||
        oldWidget.project.productionMode != widget.project.productionMode ||
        oldWidget.project.scenes.length != widget.project.scenes.length) {
      _loadMetrics();
    }
  }

  Future<void> _loadMetrics() async {
    final provider =
        widget.project.productionMode == 'premium' ? 'runway' : 'ffmpeg';
    try {
      final results = await Future.wait<dynamic>(<Future<dynamic>>[
        widget.api.estimateRender(
          projectId: widget.project.id,
          provider: provider,
        ),
        widget.api.getProjectUsage(widget.project.id),
      ]);
      if (!mounted) {
        return;
      }
      setState(() {
        _estimate = results[0] as RenderEstimate;
        _usage = results[1] as UsageSummary;
        _error = null;
      });
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Cost/usage metrics unavailable: $e');
      }
    }
  }

  Future<void> _updateSettings({
    String? mode,
    String? ratio,
    bool? offlineMode,
    double? budgetLimitUsd,
    bool includeBudgetLimit = false,
  }) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final updated = await widget.api.updateProjectSettings(
        projectId: widget.project.id,
        productionMode: mode,
        aspectRatio: ratio,
        offlineMode: offlineMode,
        budgetLimitUsd: budgetLimitUsd,
        includeBudgetLimit: includeBudgetLimit,
      );
      widget.onProjectUpdated(updated);
      await _loadMetrics();
    } catch (e) {
      if (mounted) {
        setState(() => _error = e.toString());
      }
    } finally {
      if (mounted) {
        setState(() => _busy = false);
      }
    }
  }

  Future<void> _editBudgetDialog() async {
    final ctrl = TextEditingController(
      text: widget.project.budgetLimitUsd != null
          ? widget.project.budgetLimitUsd!.toStringAsFixed(2)
          : '',
    );
    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: widget.surfaceColor,
        title: const Text('Project USD Budget Limit'),
        content: TextField(
          controller: ctrl,
          keyboardType: TextInputType.number,
          decoration: const InputDecoration(
            labelText: 'Max USD (leave empty for unlimited)',
            hintText: 'e.g. 2.50',
          ),
        ),
        actions: <Widget>[
          OutlinedButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Save Budget'),
          ),
        ],
      ),
    );
    if (saved == true && mounted) {
      final raw = ctrl.text.trim();
      final parsed = raw.isEmpty ? null : double.tryParse(raw);
      await _updateSettings(
        budgetLimitUsd: parsed,
        includeBudgetLimit: true,
      );
    }
    ctrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final mode = widget.project.productionMode;
    final ratio = widget.project.aspectRatio;
    final est = _estimate;
    final usage = _usage;

    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: widget.surfaceColor,
        border: Border.all(color: widget.borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Wrap(
            spacing: 12,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(
                'PRODUCTION MODE',
                style: TextStyle(
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.1,
                  color: widget.secondaryColor,
                ),
              ),
              for (final m in kProductionModes)
                ChoiceChip(
                  label: Text(
                    formatProductionModeLabel(m),
                    style: const TextStyle(fontSize: 11),
                  ),
                  selected: mode == m,
                  onSelected: _busy || mode == m
                      ? null
                      : (_) => _updateSettings(mode: m),
                  selectedColor: widget.inkColor,
                  labelStyle: TextStyle(
                    color: mode == m ? widget.surfaceColor : widget.inkColor,
                    fontWeight: mode == m ? FontWeight.w700 : FontWeight.w500,
                  ),
                  backgroundColor: widget.subtleColor,
                  side: BorderSide(color: widget.borderColor),
                  visualDensity: VisualDensity.compact,
                ),
              const SizedBox(width: 8),
              Text(
                'ASPECT RATIO',
                style: TextStyle(
                  fontSize: 10,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.1,
                  color: widget.secondaryColor,
                ),
              ),
              for (final r in kAspectRatios)
                ChoiceChip(
                  label: Text(
                    r,
                    style: const TextStyle(
                      fontSize: 11,
                      fontFamily: 'monospace',
                    ),
                  ),
                  selected: ratio == r,
                  onSelected: _busy || ratio == r
                      ? null
                      : (_) => _updateSettings(ratio: r),
                  selectedColor: widget.inkColor,
                  labelStyle: TextStyle(
                    color: ratio == r ? widget.surfaceColor : widget.inkColor,
                    fontWeight: ratio == r ? FontWeight.w700 : FontWeight.w500,
                  ),
                  backgroundColor: widget.subtleColor,
                  side: BorderSide(color: widget.borderColor),
                  visualDensity: VisualDensity.compact,
                ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 12,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: <Widget>[
              Text(
                mode == 'free_local'
                    ? 'Free Local: FFmpeg Ken Burns & VFX (\$0.00). Paid APIs are hard-blocked.'
                    : mode == 'free_experimental'
                        ? 'Free Experimental: Manual imports & local FFmpeg (\$0.00). Paid APIs are hard-blocked.'
                        : 'Premium: Paid providers require explicit approval dialog before every render.',
                style: TextStyle(fontSize: 11, color: widget.mutedColor),
              ),
              if (est != null)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 3,
                  ),
                  decoration: BoxDecoration(
                    color: widget.subtleColor,
                    border: Border.all(color: widget.borderColor),
                    borderRadius: BorderRadius.circular(3),
                  ),
                  child: Text(
                    est.isPaid
                        ? 'Est: \$${est.estimatedUsd.toStringAsFixed(2)} USD (${est.provider})'
                        : 'Est: \$0.00 (${est.provider})',
                    style: TextStyle(
                      fontSize: 10,
                      fontFamily: 'monospace',
                      fontWeight: FontWeight.w600,
                      color: widget.inkColor,
                    ),
                  ),
                ),
              if (usage != null && usage.totalRequests > 0)
                Text(
                  'Usage: ${usage.totalRequests} call(s) · \$${usage.totalEstimatedCostUsd.toStringAsFixed(2)} est.',
                  style: TextStyle(
                    fontSize: 10,
                    fontFamily: 'monospace',
                    color: widget.secondaryColor,
                  ),
                ),
              FilterChip(
                label: const Text(
                  'Offline Mode',
                  style: TextStyle(fontSize: 10),
                ),
                selected: widget.project.offlineMode,
                onSelected: _busy
                    ? null
                    : (v) => _updateSettings(offlineMode: v),
                selectedColor: widget.inkColor,
                labelStyle: TextStyle(
                  color: widget.project.offlineMode
                      ? widget.surfaceColor
                      : widget.inkColor,
                  fontWeight: FontWeight.w600,
                ),
                backgroundColor: widget.subtleColor,
                side: BorderSide(color: widget.borderColor),
                visualDensity: VisualDensity.compact,
              ),
              OutlinedButton(
                onPressed: _busy ? null : _editBudgetDialog,
                child: Text(
                  widget.project.budgetLimitUsd != null
                      ? 'Budget: \$${widget.project.budgetLimitUsd!.toStringAsFixed(2)}'
                      : 'Set Budget',
                  style: const TextStyle(fontSize: 10),
                ),
              ),
              OutlinedButton(
                onPressed: () async {
                  await Clipboard.setData(
                    ClipboardData(
                      text: widget.api.usageExportUrl(widget.project.id, 'csv'),
                    ),
                  );
                },
                child: const Text('Usage CSV', style: TextStyle(fontSize: 10)),
              ),
              OutlinedButton(
                onPressed: () async {
                  await Clipboard.setData(
                    ClipboardData(
                      text: widget.api.usageExportUrl(widget.project.id, 'json'),
                    ),
                  );
                },
                child: const Text('Usage JSON', style: TextStyle(fontSize: 10)),
              ),
            ],
          ),
          if (_busy)
            const Padding(
              padding: EdgeInsets.only(top: 6),
              child: LinearProgressIndicator(minHeight: 2),
            ),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                _error!,
                style: TextStyle(fontSize: 11, color: widget.inkColor),
              ),
            ),
        ],
      ),
    );
  }
}
