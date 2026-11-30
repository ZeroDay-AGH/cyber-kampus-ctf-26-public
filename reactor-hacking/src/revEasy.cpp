#include <iostream>
#include "base64.hpp"

using namespace std;
 
int main(){
    string passGiven;
    cout << "Enter the password:" <<endl;
    cin >> passGiven;

    auto passEncoded = base64::to_base64(passGiven);

    string SecretKey = "Q1RGe2FkbTFuX2MwbnRyMGxzX3RoM19yMzRjdDByfQ==";

    if (passEncoded == SecretKey) {
        cout << "Access granted!, the flag is \"" << passGiven << "\"" << endl;
    } else {
        cout << "Access denied!" << endl;
    }

    return 0;
}
