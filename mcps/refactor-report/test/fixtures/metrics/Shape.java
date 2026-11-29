package fixture.metrics;

class Shape {
  int pickTicket(int id) {
    if (id > 0) {
      return id;
    }
    return 0;
  }

  String describeTicket(int id) {
    return "ticket " + id;
  }
}
