# air2d-py
python implementation of air2d

a computer program to simulate two-dimensional axisymmetric air flow in the unsaturated zone

This software and related material (data and documentation) are made available by the U.S. Geological Survey (USGS) to be used in the public interest and the advancement of science. You may, without any fee or cost, use, copy, modify, or distribute this software, and any derivative works thereof, and its supporting documentation, subject to the USGS software User's Rights Notice.

Software User Rights Notice

This software has been approved for release by the U.S. Geological Survey (USGS). Although the software has been subjected to rigorous review, the USGS reserves the right to update the software as needed pursuant to further analysis and review. No warranty, expressed or implied, is made by the USGS or the U.S. Government as to the functionality of the software and related material nor shall the fact of release constitute any such warranty. Furthermore, the software is released on condition that neither the USGS nor the U.S. Government shall be held liable for any damages resulting from its authorized or unauthorized use.

## Linux quick start

From the AIR2D-Py repository root:

```bash
chmod +x run_air2d.sh
./run_air2d.sh
```

The launcher requires Python 3.10 or newer, creates an isolated `.venv` in the repository on first use, and installs packages from `requirements.txt`. It checks for the required Python modules on subsequent launches and reinstalls dependencies when `requirements.txt` changes. It does **not** use `sudo` or modify system Python. The first launch requires internet access if dependencies are not cached.

If your distribution lacks the `venv` module, install it with the distribution's package manager (for example, `sudo apt install python3-venv` on Debian/Ubuntu). You can override the Python interpreter with `AIR2D_PYTHON=/path/to/python3 ./run_air2d.sh`.

Streamlit serves the application locally and normally opens it in a browser at `http://localhost:8501`. Press `Ctrl+C` to stop. Arguments after the script name are passed to Streamlit, for example:

```bash
./run_air2d.sh --server.headless true --server.port 8502
```

Add `.venv/` to `.gitignore` so installed packages and local environment files are not committed. Keep the Windows `run_air2d.bat` alongside the Linux launcher for cross-platform use.
