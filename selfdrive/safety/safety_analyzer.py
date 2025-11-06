#!/usr/bin/env python3
"""
Safety System Analysis and Reporting
Provides comprehensive analysis of TC275 safety module performance
Generates detailed safety reports and health assessments
"""

import time
import json
import numpy as np
from collections import defaultdict, Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import statistics

from selfdrive.safety.tc275_safety_monitor import (
    Tc275SafetyMonitor, Tc275SafetyStatus, AsilSafetyLevel, SafetyDecision
)


@dataclass
class SafetyAnalysisResult:
    """Result of safety system analysis"""
    analysis_time: float
    total_decisions: int
    decision_breakdown: Dict[str, int]
    avg_decision_latency_ms: float
    max_decision_latency_ms: float
    min_decision_latency_ms: float
    safety_response_score: float
    confidence_level: float
    health_status: str
    critical_issues: List[str]
    recommendations: List[str]
    overall_assessment: str


@dataclass
class HealthAnalysisResult:
    """Result of health metrics analysis"""
    avg_cpu_utilization: float
    max_cpu_utilization: float
    avg_memory_usage: float
    max_memory_usage: float
    avg_temperature: float
    max_temperature: float
    temperature_trend: str
    communication_errors: int
    uptime_hours: float
    health_score: float  # 0-100
    health_status: str


@dataclass
class DecisionPattern:
    """Pattern analysis for safety decisions"""
    pattern_type: str  # 'temporal', 'conditional', 'severity'
    frequency: float
    confidence: float
    examples: List[Dict]
    impact_assessment: str


class SafetyAnalyzer:
    """
    Comprehensive safety system analyzer
    Provides detailed analysis of TC275 safety module performance
    """
    
    def __init__(self, analysis_window_hours: float = 24.0):
        self.analysis_window_hours = analysis_window_hours
        self.analysis_window_seconds = analysis_window_hours * 3600
        
        # Analysis thresholds
        self.latency_warning_threshold = 50.0  # 50ms
        self.latency_critical_threshold = 100.0  # 100ms
        self.cpu_warning_threshold = 70.0  # 70%
        self.cpu_critical_threshold = 85.0  # 85%
        self.temp_warning_threshold = 70.0  # 70°C
        self.temp_critical_threshold = 80.0  # 80°C
        self.confidence_threshold = 0.8  # 80%
        
    def analyze_safety_system(self, monitor: Tc275SafetyMonitor) -> SafetyAnalysisResult:
        """Perform comprehensive safety system analysis"""
        analysis_time = time.time()
        
        # Get recent decisions
        recent_decisions = monitor.get_recent_decisions(1000)  # Last 1000 decisions
        
        # Analyze decision patterns
        decision_breakdown = self._analyze_decision_breakdown(recent_decisions)
        latency_stats = self._analyze_latency_patterns(recent_decisions)
        
        # Get health metrics
        health_summary = monitor.get_health_summary()
        health_analysis = self._analyze_health_metrics(health_summary)
        
        # Calculate safety scores
        safety_response_score = self._calculate_safety_response_score(
            recent_decisions, latency_stats, health_analysis
        )
        
        confidence_level = self._calculate_confidence_level(recent_decisions)
        
        # Identify issues
        critical_issues = self._identify_critical_issues(
            recent_decisions, latency_stats, health_analysis
        )
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            recent_decisions, latency_stats, health_analysis, critical_issues
        )
        
        # Overall assessment
        overall_assessment = self._generate_overall_assessment(
            safety_response_score, confidence_level, critical_issues
        )
        
        return SafetyAnalysisResult(
            analysis_time=analysis_time,
            total_decisions=len(recent_decisions),
            decision_breakdown=decision_breakdown,
            avg_decision_latency_ms=latency_stats['avg'],
            max_decision_latency_ms=latency_stats['max'],
            min_decision_latency_ms=latency_stats['min'],
            safety_response_score=safety_response_score,
            confidence_level=confidence_level,
            health_status=health_analysis.health_status,
            critical_issues=critical_issues,
            recommendations=recommendations,
            overall_assessment=overall_assessment
        )
        
    def _analyze_decision_breakdown(self, decisions: List[SafetyDecision]) -> Dict[str, int]:
        """Analyze breakdown of safety decisions"""
        breakdown = Counter()
        for decision in decisions:
            breakdown[decision.decision_type] += 1
        return dict(breakdown)
        
    def _analyze_latency_patterns(self, decisions: List[SafetyDecision]) -> Dict[str, float]:
        """Analyze latency patterns in safety decisions"""
        if not decisions:
            return {'avg': 0.0, 'min': 0.0, 'max': 0.0, 'std': 0.0}
            
        latencies = [d.response_time_ms for d in decisions]
        
        return {
            'avg': statistics.mean(latencies),
            'min': min(latencies),
            'max': max(latencies),
            'std': statistics.stdev(latencies) if len(latencies) > 1 else 0.0,
            'p50': statistics.median(latencies),
            'p95': np.percentile(latencies, 95),
            'p99': np.percentile(latencies, 99)
        }
        
    def _analyze_health_metrics(self, health_summary: Dict) -> HealthAnalysisResult:
        """Analyze health metrics"""
        # For this analysis, we'll use current values as averages
        # In a real implementation, we'd have historical data
        
        cpu_util = health_summary.get('cpu_utilization', 0)
        memory_usage = health_summary.get('memory_usage', 0)
        temperature = health_summary.get('temperature', 0)
        comm_errors = health_summary.get('communication_errors', 0)
        uptime = health_summary.get('uptime', 0)
        
        # Calculate health score
        health_score = 100.0
        
        # CPU impact
        if cpu_util > self.cpu_critical_threshold:
            health_score -= 30
        elif cpu_util > self.cpu_warning_threshold:
            health_score -= 15
            
        # Memory impact
        if memory_usage > 90:
            health_score -= 20
        elif memory_usage > 80:
            health_score -= 10
            
        # Temperature impact
        if temperature > self.temp_critical_threshold:
            health_score -= 25
        elif temperature > self.temp_warning_threshold:
            health_score -= 15
            
        # Communication errors impact
        if comm_errors > 10:
            health_score -= 20
        elif comm_errors > 5:
            health_score -= 10
            
        health_score = max(0.0, health_score)
        
        # Determine health status
        if health_score >= 90:
            health_status = "EXCELLENT"
        elif health_score >= 80:
            health_status = "GOOD"
        elif health_score >= 70:
            health_status = "FAIR"
        elif health_score >= 60:
            health_status = "POOR"
        else:
            health_status = "CRITICAL"
            
        return HealthAnalysisResult(
            avg_cpu_utilization=cpu_util,
            max_cpu_utilization=cpu_util,
            avg_memory_usage=memory_usage,
            max_memory_usage=memory_usage,
            avg_temperature=temperature,
            max_temperature=temperature,
            temperature_trend="STABLE",  # Would need historical data
            communication_errors=comm_errors,
            uptime_hours=uptime / 3600,
            health_score=health_score,
            health_status=health_status
        )
        
    def _calculate_safety_response_score(self, decisions: List[SafetyDecision], 
                                       latency_stats: Dict, health_analysis: HealthAnalysisResult) -> float:
        """Calculate overall safety response score"""
        score = 100.0
        
        # Latency impact
        avg_latency = latency_stats['avg']
        if avg_latency > self.latency_critical_threshold:
            score -= 30
        elif avg_latency > self.latency_warning_threshold:
            score -= 15
            
        # Latency consistency impact
        latency_std = latency_stats['std']
        if latency_std > 20.0:  # High variability
            score -= 10
            
        # Decision distribution impact
        if decisions:
            allow_ratio = sum(1 for d in decisions if d.decision_type == 'allow') / len(decisions)
            if allow_ratio < 0.5:  # Too many denials
                score -= 15
            elif allow_ratio > 0.95:  # Too permissive
                score -= 10
                
        # Health impact
        health_factor = health_analysis.health_score / 100.0
        score *= health_factor
        
        return max(0.0, min(100.0, score))
        
    def _calculate_confidence_level(self, decisions: List[SafetyDecision]) -> float:
        """Calculate confidence level based on decision consistency"""
        if not decisions:
            return 0.0
            
        # Analyze recent decision consistency
        recent_decisions = decisions[-100:] if len(decisions) > 100 else decisions
        
        # Check for patterns of consistent decisions
        decision_types = [d.decision_type for d in recent_decisions]
        type_counts = Counter(decision_types)
        
        # High confidence if most decisions are of the same type
        most_common_count = type_counts.most_common(1)[0][1] if type_counts else 0
        consistency_ratio = most_common_count / len(recent_decisions) if recent_decisions else 0
        
        # Consider severity consistency
        severities = [d.severity for d in recent_decisions]
        severity_std = statistics.stdev(severities) if len(severities) > 1 else 0.0
        
        # Lower confidence if severity varies greatly
        severity_factor = max(0.0, 1.0 - (severity_std / 5.0))
        
        confidence = consistency_ratio * severity_factor
        return min(1.0, confidence)
        
    def _identify_critical_issues(self, decisions: List[SafetyDecision], 
                                 latency_stats: Dict, health_analysis: HealthAnalysisResult) -> List[str]:
        """Identify critical safety issues"""
        issues = []
        
        # Latency issues
        if latency_stats['avg'] > self.latency_critical_threshold:
            issues.append(f"Critical: Average decision latency {latency_stats['avg']:.1f}ms exceeds threshold")
        elif latency_stats['avg'] > self.latency_warning_threshold:
            issues.append(f"Warning: Average decision latency {latency_stats['avg']:.1f}ms is high")
            
        if latency_stats['max'] > self.latency_critical_threshold * 2:
            issues.append(f"Critical: Maximum decision latency {latency_stats['max']:.1f}ms is very high")
            
        # Decision pattern issues
        if decisions:
            deny_ratio = sum(1 for d in decisions if d.decision_type == 'deny') / len(decisions)
            if deny_ratio > 0.3:  # More than 30% denials
                issues.append(f"Warning: High denial rate {deny_ratio*100:.1f}% may indicate system issues")
                
            # High severity decisions
            high_severity_count = sum(1 for d in decisions if d.severity >= 8)
            if high_severity_count > len(decisions) * 0.1:  # More than 10% high severity
                issues.append(f"Warning: High rate of critical safety decisions ({high_severity_count})")
                
        # Health issues
        if health_analysis.health_score < 60:
            issues.append(f"Critical: System health score {health_analysis.health_score:.1f} is very low")
        elif health_analysis.health_score < 80:
            issues.append(f"Warning: System health score {health_analysis.health_score:.1f} is below optimal")
            
        if health_analysis.max_temperature > self.temp_critical_threshold:
            issues.append(f"Critical: Maximum temperature {health_analysis.max_temperature:.1f}°C exceeds safe limit")
        elif health_analysis.max_temperature > self.temp_warning_threshold:
            issues.append(f"Warning: Maximum temperature {health_analysis.max_temperature:.1f}°C is elevated")
            
        if health_analysis.communication_errors > 10:
            issues.append(f"Warning: High communication error count ({health_analysis.communication_errors})")
            
        return issues
        
    def _generate_recommendations(self, decisions: List[SafetyDecision], 
                                 latency_stats: Dict, health_analysis: HealthAnalysisResult,
                                 critical_issues: List[str]) -> List[str]:
        """Generate recommendations based on analysis"""
        recommendations = []
        
        # Latency recommendations
        if any('latency' in issue for issue in critical_issues):
            recommendations.append("Consider optimizing safety decision algorithms to reduce latency")
            recommendations.append("Check for network or communication delays in safety module")
            
        # Health recommendations
        if health_analysis.max_temperature > self.temp_warning_threshold:
            recommendations.append("Improve system cooling to maintain optimal operating temperature")
            
        if health_analysis.avg_cpu_utilization > self.cpu_warning_threshold:
            recommendations.append("Consider load balancing or performance optimization")
            
        if health_analysis.communication_errors > 5:
            recommendations.append("Investigate and resolve communication issues with safety module")
            
        # Decision pattern recommendations
        if decisions:
            deny_ratio = sum(1 for d in decisions if d.decision_type == 'deny') / len(decisions)
            if deny_ratio > 0.2:
                recommendations.append("Review safety parameters - high denial rate may indicate overly conservative settings")
                
        # General recommendations
        if health_analysis.health_score < 90:
            recommendations.append("Schedule preventive maintenance to improve system health")
            
        if not recommendations:
            recommendations.append("System operating within normal parameters - continue monitoring")
            
        return recommendations
        
    def _generate_overall_assessment(self, safety_response_score: float, 
                                   confidence_level: float, critical_issues: List[str]) -> str:
        """Generate overall system assessment"""
        critical_count = sum(1 for issue in critical_issues if issue.startswith('Critical'))
        warning_count = sum(1 for issue in critical_issues if issue.startswith('Warning'))
        
        if critical_count > 0:
            return "CRITICAL - Immediate attention required"
        elif warning_count > 2 or safety_response_score < 70:
            return "DEGRADED - Monitoring and improvements recommended"
        elif warning_count > 0 or safety_response_score < 85:
            return "FAIR - Minor issues detected"
        elif safety_response_score >= 90 and confidence_level >= 0.9:
            return "EXCELLENT - System operating optimally"
        else:
            return "GOOD - System operating normally"
            
    def generate_safety_report(self, analysis_result: SafetyAnalysisResult) -> str:
        """Generate formatted safety report"""
        report_time = datetime.fromtimestamp(analysis_result.analysis_time)
        
        report = f"""
TC275 SAFETY SYSTEM ANALYSIS REPORT
Generated: {report_time.strftime('%Y-%m-%d %H:%M:%S')}

=== OVERALL ASSESSMENT ===
{analysis_result.overall_assessment}
Safety Response Score: {analysis_result.safety_response_score:.1f}/100
Confidence Level: {analysis_result.confidence_level:.2f}
Health Status: {analysis_result.health_status}

=== DECISION ANALYSIS ===
Total Decisions Analyzed: {analysis_result.total_decisions}
Decision Breakdown:
"""
        
        for decision_type, count in analysis_result.decision_breakdown.items():
            percentage = (count / analysis_result.total_decisions * 100) if analysis_result.total_decisions > 0 else 0
            report += f"  {decision_type.upper()}: {count} ({percentage:.1f}%)\n"
            
        report += f"""
Latency Statistics:
  Average: {analysis_result.avg_decision_latency_ms:.2f}ms
  Minimum: {analysis_result.min_decision_latency_ms:.2f}ms
  Maximum: {analysis_result.max_decision_latency_ms:.2f}ms

=== CRITICAL ISSUES ===
"""
        
        if analysis_result.critical_issues:
            for i, issue in enumerate(analysis_result.critical_issues, 1):
                report += f"{i}. {issue}\n"
        else:
            report += "No critical issues identified.\n"
            
        report += """
=== RECOMMENDATIONS ===
"""
        
        if analysis_result.recommendations:
            for i, recommendation in enumerate(analysis_result.recommendations, 1):
                report += f"{i}. {recommendation}\n"
        else:
            report += "No recommendations at this time.\n"
            
        return report
        
    def analyze_decision_patterns(self, decisions: List[SafetyDecision]) -> List[DecisionPattern]:
        """Analyze patterns in safety decisions"""
        patterns = []
        
        if not decisions:
            return patterns
            
        # Temporal patterns
        temporal_pattern = self._analyze_temporal_patterns(decisions)
        if temporal_pattern:
            patterns.append(temporal_pattern)
            
        # Conditional patterns
        conditional_patterns = self._analyze_conditional_patterns(decisions)
        patterns.extend(conditional_patterns)
        
        # Severity patterns
        severity_pattern = self._analyze_severity_patterns(decisions)
        if severity_pattern:
            patterns.append(severity_pattern)
            
        return patterns
        
    def _analyze_temporal_patterns(self, decisions: List[SafetyDecision]) -> Optional[DecisionPattern]:
        """Analyze temporal patterns in decisions"""
        if len(decisions) < 10:
            return None
            
        # Look for bursts of activity
        timestamps = [d.timestamp for d in decisions]
        time_diffs = [timestamps[i+1] - timestamps[i] for i in range(len(timestamps)-1)]
        
        avg_interval = statistics.mean(time_diffs)
        short_intervals = [diff for diff in time_diffs if diff < avg_interval * 0.5]
        
        if len(short_intervals) > len(time_diffs) * 0.3:  # 30% are short intervals
            return DecisionPattern(
                pattern_type='temporal',
                frequency=len(short_intervals) / len(time_diffs),
                confidence=0.8,
                examples=[{'pattern': 'burst_activity', 'avg_interval': avg_interval}],
                impact_assessment='High frequency of safety decisions may indicate unstable conditions'
            )
            
        return None
        
    def _analyze_conditional_patterns(self, decisions: List[SafetyDecision]) -> List[DecisionPattern]:
        """Analyze conditional patterns based on parameters"""
        patterns = []
        
        # Group decisions by weather conditions
        weather_decisions = [d for d in decisions if 'visibility_km' in d.parameters]
        if len(weather_decisions) > 5:
            low_visibility = [d for d in weather_decisions if d.parameters.get('visibility_km', 10) < 2.0]
            if len(low_visibility) > len(weather_decisions) * 0.6:
                patterns.append(DecisionPattern(
                    pattern_type='conditional',
                    frequency=len(low_visibility) / len(weather_decisions),
                    confidence=0.9,
                    examples=[{'condition': 'low_visibility', 'count': len(low_visibility)}],
                    impact_assessment='System frequently limits performance in low visibility conditions'
                ))
                
        return patterns
        
    def _analyze_severity_patterns(self, decisions: List[SafetyDecision]) -> Optional[DecisionPattern]:
        """Analyze severity patterns"""
        if len(decisions) < 10:
            return None
            
        severities = [d.severity for d in decisions]
        high_severity_count = sum(1 for s in severities if s >= 8)
        
        if high_severity_count > len(decisions) * 0.2:  # 20% are high severity
            return DecisionPattern(
                pattern_type='severity',
                frequency=high_severity_count / len(decisions),
                confidence=0.85,
                examples=[{'high_severity_count': high_severity_count, 'total': len(decisions)}],
                impact_assessment='High rate of critical safety interventions'
            )
            
        return None


def main():
    """Main function for testing safety analyzer"""
    from selfdrive.safety.tc275_safety_monitor import Tc275SafetyMonitor
    
    # Create safety monitor and analyzer
    monitor = Tc275SafetyMonitor()
    analyzer = SafetyAnalyzer()
    
    try:
        # Start monitoring
        monitor.start_monitoring()
        
        print("Safety analyzer test started. Collecting data...")
        
        # Collect data for a while
        time.sleep(30)  # 30 seconds of data collection
        
        # Perform analysis
        print("Performing safety system analysis...")
        analysis_result = analyzer.analyze_safety_system(monitor)
        
        # Generate and print report
        report = analyzer.generate_safety_report(analysis_result)
        print(report)
        
        # Analyze decision patterns
        decisions = monitor.get_recent_decisions(100)
        patterns = analyzer.analyze_decision_patterns(decisions)
        
        if patterns:
            print("\n=== DECISION PATTERNS ===")
            for i, pattern in enumerate(patterns, 1):
                print(f"{i}. {pattern.pattern_type.upper()} Pattern:")
                print(f"   Frequency: {pattern.frequency:.2f}")
                print(f"   Confidence: {pattern.confidence:.2f}")
                print(f"   Impact: {pattern.impact_assessment}")
                print()
        else:
            print("\nNo significant decision patterns identified.")
            
    except KeyboardInterrupt:
        print("\nStopping safety analyzer...")
    finally:
        monitor.stop_monitoring()


if __name__ == "__main__":
    main()