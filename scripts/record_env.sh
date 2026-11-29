#!/usr/bin/env bash
# Records the hardware/software environment for the methodology section.
# Run once before the experiments:  bash scripts/record_env.sh
mkdir -p results
{
  echo "# Environment recorded $(date '+%Y-%m-%d %H:%M:%S')"
  echo "## OS";        uname -a; (lsb_release -d 2>/dev/null || grep PRETTY_NAME /etc/os-release)
  echo "## CPU";       lscpu
  echo "## Memory";    free -h
  echo "## Disk (working directory)"; df -h . | tail -2
  echo "## Compiler";  g++ --version | head -1
  echo "## CMake";     cmake --version | head -1
  echo "## Capstone (C library)"; pkg-config --modversion capstone
  echo "## Capstone (Python)";    python3 -c "import capstone;print(capstone.__version__)" 2>&1
  echo "## MPI";       (mpirun --version 2>&1 | head -1) || echo "not installed yet"
  echo "## CPU governor"; cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || echo "n/a"
} > results/environment.txt
echo "wrote results/environment.txt"
